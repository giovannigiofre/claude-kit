#!/usr/bin/env python3
"""Technical audit of the pages a run fetched: the on-page facts that cost clicks. No model, no network.

  site_audit.py <dir> --origin https://site [--links links.tsv] [--robots robots.txt] [--out audit.json]
  site_audit.py <dir> --origin https://site --list-links      internal link targets, one URL a line

<dir> is a run's html/ folder (files named in _paths.tsv, with the final URL after redirects) or a built site (dist/), as for schema_lint.py.
--links is a tab-separated "<status>\\t<url>" file (pull.sh writes it by fetching --list-links' URLs);
--robots is the site's robots.txt. Exit 1 when any page has an error.

The check list follows OpenSEO's audit reporters (https://github.com/every-app/open-seo, MIT,
src/server/lib/audit/issues/), reimplemented here, no code copied, and cut to what a small calculator
site can lose clicks on. Errors become `tech-fix` candidates in score.py, on pages with impressions:
  error  missing-title, noindex, canonical-elsewhere, canonical-multiple, duplicate-title (among
         indexable self-canonical pages), hreflang-invalid, hreflang-no-self, hreflang-not-reciprocal,
         broken-internal-link (a link to a 4xx/5xx URL on the site)
  warn   missing-meta-description, duplicate-meta-description, missing-h1, multiple-h1, title-too-long,
         canonical-missing, redirecting-internal-link, html-lang-mismatch
Site level (owner notes, never a PR: blocking a crawler is the owner's decision):
  robots.txt that blocks a search or AI-search crawler from the whole site.
"""

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schema_lint import pages  # noqa: E402  (same page walk: run html/ or a built dist/)

TITLE_MAX = 60
# Crawlers that fetch pages for search results or AI answers. Training crawlers (GPTBot, Google-Extended,
# ClaudeBot, CCBot) are left out: blocking them is a legitimate choice that costs no live answer.
SEARCH_BOTS = ("Googlebot", "Bingbot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Claude-SearchBot",
               "Claude-User", "DuckDuckBot")
HREFLANG = re.compile(r"^(x-default|[a-z]{2,3}(-[A-Za-z]{4})?(-([A-Za-z]{2}|\d{3}))?)$", re.I)
SKIP_HREF = re.compile(r"^(javascript:|mailto:|tel:|#|data:)", re.I)
ASSET = re.compile(r"\.(png|jpe?g|gif|svg|webp|avif|ico|css|js|mjs|json|xml|txt|pdf|woff2?|ttf|map)$", re.I)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.in_title, self.title_done = None, False, False
        self.svg = 0
        self.lang = None
        self.description = None
        self.robots = []
        self.canonicals = []
        self.hreflang = []  # (code, href)
        self.h1 = 0
        self.links = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "svg":
            self.svg += 1
        elif tag == "html" and a.get("lang"):
            self.lang = a["lang"].strip()
        elif tag == "title" and not self.svg and not self.title_done:
            self.in_title, self.title = True, self.title or ""
        elif tag == "meta":
            name = a.get("name", "").lower()
            if name == "description" and self.description is None:
                self.description = a.get("content", "").strip()
            elif name in ("robots", "googlebot"):
                self.robots.append(a.get("content", "").lower())
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel and a.get("href"):
                self.canonicals.append(a["href"].strip())
            elif "alternate" in rel and a.get("hreflang"):
                self.hreflang.append((a["hreflang"].strip(), a.get("href", "").strip()))
        elif tag == "h1":
            self.h1 += 1
        elif tag == "a" and a.get("href") and "nofollow" not in a.get("rel", "").lower():
            self.links.append(a["href"].strip())

    def handle_endtag(self, tag):
        if tag == "svg" and self.svg:
            self.svg -= 1
        elif tag == "title" and self.in_title:
            self.in_title, self.title_done = False, True

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def norm(url: str) -> str:
    """Scheme+host lowercased, no fragment, no query: the identity of a page on these static sites."""
    s = urlsplit(url)
    return urlunsplit((s.scheme.lower(), s.netloc.lower(), s.path or "/", "", ""))


def parse(path: str, f: Path, origin: str) -> dict:
    p = Page()
    p.feed(f.read_text(errors="replace"))
    url = norm(origin + path)
    title = re.sub(r"\s+", " ", p.title or "").strip()
    links = []
    for h in p.links:
        if SKIP_HREF.match(h):
            continue
        target = norm(urljoin(url, h))
        if urlsplit(target).netloc == urlsplit(url).netloc and not ASSET.search(urlsplit(target).path):
            links.append(target)
    return {"path": path, "url": url, "title": title, "description": p.description, "lang": p.lang,
            "noindex": any("noindex" in r or r.strip() == "none" for r in p.robots),
            "canonicals": [norm(urljoin(url, c)) for c in p.canonicals],
            "hreflang": [(c, norm(urljoin(url, h)) if h else "") for c, h in p.hreflang],
            "h1": p.h1, "links": sorted(set(links))}


def page_issues(pg: dict) -> list[dict]:
    out = []

    def add(code, severity, detail):
        out.append({"code": code, "severity": severity, "detail": detail})

    if not pg["title"]:
        add("missing-title", "error", "no <title>")
    elif len(pg["title"]) > TITLE_MAX:
        add("title-too-long", "warn", f"title is {len(pg['title'])} characters (Google cuts at about {TITLE_MAX})")
    if not pg["description"]:
        add("missing-meta-description", "warn", "no meta description: Google writes its own snippet")
    if pg["noindex"]:
        add("noindex", "error", "meta robots noindex on a page Google shows: it will drop out of the index")
    canon = sorted(set(pg["canonicals"]))
    if len(canon) > 1:
        add("canonical-multiple", "error", f"{len(canon)} different canonicals: Google ignores them all ({', '.join(canon)})")
    elif canon and canon[0] != pg["url"]:
        add("canonical-elsewhere", "error", f"canonical points to {canon[0]}, not to this page: its clicks move there or vanish")
    elif not canon:
        add("canonical-missing", "warn", "no canonical link")
    if pg["h1"] == 0:
        add("missing-h1", "warn", "no <h1>")
    elif pg["h1"] > 1:
        add("multiple-h1", "warn", f"{pg['h1']} <h1> elements")
    if pg["hreflang"]:
        bad = [c for c, _ in pg["hreflang"] if not HREFLANG.match(c)]
        if bad:
            add("hreflang-invalid", "error", f"hreflang code(s) not ISO 639-1 [+ region]: {', '.join(bad)}")
        own = [c for c, h in pg["hreflang"] if h == pg["url"]]
        if not own:
            add("hreflang-no-self", "error", "the hreflang set does not list this page itself")
        elif pg["lang"] and own[0].lower() != "x-default" \
                and own[0].split("-")[0].lower() != pg["lang"].split("-")[0].lower():
            add("html-lang-mismatch", "warn", f"<html lang={pg['lang']}> but hreflang says {own[0]}")
    return out


def cross_page(parsed: list[dict], issues: dict, links: dict) -> None:
    """Duplicates among indexable self-canonical pages, hreflang return links, broken internal links."""
    by_url = {p["url"]: p for p in parsed}
    dup_ok = [p for p in parsed if not p["noindex"] and (not p["canonicals"] or p["canonicals"][0] == p["url"])]
    for field, code, sev in (("title", "duplicate-title", "error"), ("description", "duplicate-meta-description", "warn")):
        groups: dict[str, list[str]] = {}
        for p in dup_ok:
            if p[field]:
                groups.setdefault(p[field].strip().lower(), []).append(p["path"])
        for paths in groups.values():
            if len(paths) > 1:
                for path in paths:
                    others = [x for x in paths if x != path][:3]
                    issues[path].append({"code": code, "severity": sev, "detail": f"same {field} as {', '.join(others)}"})
    for p in parsed:
        for code, href in p["hreflang"]:
            other = by_url.get(href)
            if other is None or other is p:
                continue
            if p["url"] not in {h for _, h in other["hreflang"]}:
                issues[p["path"]].append({"code": "hreflang-not-reciprocal", "severity": "error",
                                          "detail": f"lists {href} as {code}, which does not link back: Google ignores the pair"})
    for p in parsed:
        broken = [u for u in p["links"] if links.get(u, 0) >= 400]
        moved = [u for u in p["links"] if 300 <= links.get(u, 0) < 400]
        if broken:
            issues[p["path"]].append({"code": "broken-internal-link", "severity": "error",
                                      "detail": "links to " + ", ".join(f"{u} ({links[u]})" for u in broken[:5])})
        if moved:
            issues[p["path"]].append({"code": "redirecting-internal-link", "severity": "warn",
                                      "detail": "links to redirects: " + ", ".join(moved[:5])})


def robots_blocks(text: str) -> list[str]:
    """Crawlers in SEARCH_BOTS that robots.txt keeps off the whole site ("Disallow: /" without an
    "Allow: /" in the group that applies to them; a named group wins over "*")."""
    groups, agents, rules, last_was_agent = [], [], [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            if not last_was_agent and agents:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(v.lower())
            last_was_agent = True
        elif k in ("allow", "disallow"):
            rules.append((k, v))
            last_was_agent = False
    if agents:
        groups.append((agents, rules))
    blocked = []
    for bot in SEARCH_BOTS:
        named = [r for a, r in groups if bot.lower() in a]
        star = [r for a, r in groups if "*" in a]
        rules = [x for r in (named or star) for x in r]
        if ("disallow", "/") in rules and ("allow", "/") not in rules:
            blocked.append(bot)
    return blocked


def finals(root: Path) -> dict:
    """path -> the URL the fetch ended on, from the third column pull.sh writes in _paths.tsv."""
    tsv = root / "_paths.tsv"
    rows = [line.split("\t") for line in tsv.read_text().splitlines()] if tsv.exists() else []
    return {r[1]: r[2] for r in rows if len(r) >= 3 and r[2]}


def fetched(root: Path, origin: str):
    """The pages to audit, without those that redirected elsewhere (GSC still lists some old URLs)."""
    final = finals(root)
    skipped = []
    out = []
    for path, f in pages(root):
        to = final.get(path)
        if to and norm(to) != norm(origin + path):
            skipped.append({"path": path, "to": to})
            continue
        out.append(parse(path, f, origin))
    return out, skipped


def audit(root: Path, origin: str, links: dict, robots: str | None) -> dict:
    parsed, redirected = fetched(root, origin.rstrip("/"))
    issues = {p["path"]: page_issues(p) for p in parsed}
    cross_page(parsed, issues, links)
    report = [{"path": path, "issues": iss} for path, iss in issues.items() if iss]
    site = []
    if robots is not None:
        blocked = robots_blocks(robots)
        if blocked:
            site.append({"code": "robots-blocks-search", "severity": "error",
                         "detail": f"robots.txt keeps {', '.join(blocked)} off the whole site: those engines cannot show or cite it"})
    errors = sum(1 for p in report for i in p["issues"] if i["severity"] == "error")
    return {"pages_checked": len(parsed), "links_checked": len(links), "pages_with_issues": len(report),
            "errors": errors, "pages": report, "site": site, "redirected": redirected}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--origin", required=True)
    ap.add_argument("--links")
    ap.add_argument("--robots")
    ap.add_argument("--out")
    ap.add_argument("--list-links", action="store_true")
    a = ap.parse_args()
    root = Path(a.dir)
    if a.list_links:
        seen = sorted({u for pg in fetched(root, a.origin.rstrip("/"))[0] for u in pg["links"]})
        print("\n".join(seen))
        return 0
    links = {}
    if a.links and Path(a.links).exists():
        for line in Path(a.links).read_text().splitlines():
            code, _, url = line.partition("\t")
            if code.isdigit() and url:
                links[norm(url)] = int(code)
    robots = Path(a.robots).read_text(errors="replace") if a.robots and Path(a.robots).is_file() else None
    out = audit(root, a.origin, links, robots)
    if a.out:
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for p in out["pages"]:
        for i in p["issues"]:
            if i["severity"] == "error":
                print(f"error {p['path']}  {i['code']}: {i['detail']}")
    for i in out["site"]:
        print(f"site  {i['code']}: {i['detail']}")
    print(f"site audit: {out['errors']} errors on {out['pages_with_issues']} pages with issues "
          f"({out['pages_checked']} pages, {out['links_checked']} links checked)")
    return 1 if out["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
