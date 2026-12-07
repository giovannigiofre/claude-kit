#!/usr/bin/env python3
"""The AI-citation panel on several answer engines, under the owner's subscriptions. No API key.

  panel_engines.py --project P [--today YYYY-MM-DD] [--state DIR] [--engines E,E] [--prompts ID,ID]
                   [--workers 4] [--timeout 300] [--out FILE]

Run by the seo-growth agent at step 3 (when candidates.json says panel_due), never by the precheck:
each call is a model call. Every fixed prompt in SITE/panel.json goes, worded the same, to each engine:
  claude:<model>     `claude -p` with only WebSearch and WebFetch, on the Claude subscription login
                     (ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN are removed from the child's environment,
                     so it can never bill the API)
  opencode:<model>   `opencode run` on an OpenCode Go model with only websearch and webfetch allowed
The script reads no credential: each CLI uses its own login. Engines come from thresholds.json
(ai_panel.engines); the first is the baseline whose `cited` the 3-runs rule in score.py reads, so the
panel's history stays comparable when engines are added.

What is recorded comes from the answer text, not from a model's judgement: `cited` when a URL on the
site's domain is in the answer, `rank` its place among the cited domains, `mentioned` when the answer
names the site (domain, the name before the TLD, site.json brand_names) without citing it, and up to 5
other cited domains. This is a proxy: engines answer through their tool's search, not as ChatGPT or
Google AI Overviews would. Writes STATE/panel/<today>.json:
  {"date", "engines": [...], "results": [{"id", "cited", "mentioned", "rank", "competitors",
                                          "engines": {"<engine>": {"cited", "mentioned", "rank", "competitors", "error"}}}]}
Exit 0 when at least the baseline engine answered every prompt, 1 otherwise (the file is still written).
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ledger as ledger_mod  # noqa: E402
from score import DATA, read, site_dir  # noqa: E402

WRAP = ("Search the web before answering. Answer in the language of the question.\n"
        "At the end, list every URL you cited, one per line, each prefixed with SOURCE: .\n\nQuestion: {prompt}")
URL = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
DROP_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")
OPENCODE_AGENT = {"description": "Answers one question with web search, for the seo-growth panel", "mode": "primary",
                  "permissions": [{"action": "*", "resource": "*", "effect": "deny"},
                                  {"action": "websearch", "resource": "*", "effect": "allow"},
                                  {"action": "webfetch", "resource": "*", "effect": "allow"}]}


def host_of(url: str) -> str:
    return re.sub(r"^www\.", "", (urlsplit(url).hostname or "").lower())


def brand_names(site: dict) -> set[str]:
    host = host_of(site.get("origin", ""))
    stem = host.rsplit(".", 1)[0] if "." in host else host
    return {n.lower() for n in [host, stem, *(site.get("brand_names") or [])] if len(n) >= 3}


def judge(text: str, site: dict) -> dict:
    """cited / rank / mentioned / competitors from an answer's text."""
    own = host_of(site.get("origin", ""))
    domains = []
    for u in URL.findall(text or ""):
        h = host_of(u.rstrip(".,;:"))
        if h and h not in domains:
            domains.append(h)
    is_own = lambda h: h == own or h.endswith("." + own)
    rank = next((i + 1 for i, h in enumerate(domains) if is_own(h)), None)
    prose = URL.sub(" ", text or "").lower()
    named = any(re.search(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])", prose) for n in brand_names(site))
    return {"cited": rank is not None, "rank": rank, "mentioned": named and rank is None,
            "competitors": [h for h in domains if not is_own(h)][:5]}


def child_env(extra=None) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in DROP_ENV}
    env.update(extra or {})
    return env


def ask_claude(model: str, prompt: str, timeout: int, cwd: str) -> tuple[str, str | None]:
    cmd = ["claude", "-p", WRAP.format(prompt=prompt), "--model", model, "--output-format", "json",
           "--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch", "--strict-mcp-config",
           "--no-session-persistence", "--max-turns", "12"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=child_env(),
                       stdin=subprocess.DEVNULL)
    try:
        out = json.loads(r.stdout)
    except json.JSONDecodeError:
        return "", f"claude exited {r.returncode}: {(r.stderr or r.stdout).strip()[-200:]}"
    if out.get("is_error"):
        return out.get("result") or "", f"claude: {out.get('subtype') or 'error'}"
    return out.get("result") or "", None


def ask_opencode(model: str, prompt: str, timeout: int, cwd: str) -> tuple[str, str | None]:
    env = child_env({"OPENCODE_DISABLE_PROJECT_CONFIG": "1", "OPENCODE_DISABLE_FREE_MODELS": "1",
                     "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS": "1",
                     "OPENCODE_CONFIG_CONTENT": json.dumps({"agents": {"seo-panel": {**OPENCODE_AGENT, "model": model}}})})
    cmd = ["opencode", "run", "--standalone", "--archived", "--format", "json", "--agent", "seo-panel", "-m", model,
           "--title", "seo-growth panel", WRAP.format(prompt=prompt)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env, stdin=subprocess.DEVNULL)
    texts, error, search_off = [], None, False
    for line in r.stdout.splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        part = e.get("part") or {}
        if part.get("type") == "text" and part.get("text"):
            texts.append(part["text"])
        if part.get("tool") == "websearch" and (part.get("state") or {}).get("error") == "Web search cancelled":
            search_off = True
        if e.get("type") == "error":
            error = ((e.get("error") or {}).get("message") or "error")[:200]
    text = texts[-1] if texts else ""
    if search_off:
        # OpenCode asks once which search provider to allow; a headless run cannot answer it, so the model
        # fell back to fetching pages. The owner answers it once in the OpenCode app.
        error = "websearch not enabled in OpenCode (answer its one-time 'Web Search' question in the app)"
    elif not text:
        error = error or f"opencode exited {r.returncode}"
    return text, error


def ask(engine: str, prompt: str, timeout: int) -> tuple[str, str | None]:
    kind, _, model = engine.partition(":")
    with tempfile.TemporaryDirectory(prefix="seo-panel-") as cwd:  # an empty folder: no repo, nothing to read
        try:
            if kind == "claude":
                return ask_claude(model or "sonnet", prompt, timeout, cwd)
            if kind == "opencode":
                return ask_opencode(model, prompt, timeout, cwd)
            return "", f"unknown engine {engine}"
        except subprocess.TimeoutExpired:
            return "", f"timed out after {timeout}s"
        except FileNotFoundError:
            return "", f"{kind} is not installed"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--today")
    ap.add_argument("--state")
    ap.add_argument("--engines")
    ap.add_argument("--prompts")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--out")
    a = ap.parse_args()
    sd = site_dir(a.project)
    site = read(sd / "site.json")
    if not isinstance(site, dict):
        sys.exit(f"no site data for {a.project!r}: {sd / 'site.json'}")
    panel = read(sd / "panel.json", {}) or {}
    prompts = panel.get("prompts", []) if isinstance(panel, dict) else panel
    if a.prompts:
        keep = set(a.prompts.split(","))
        prompts = [p for p in prompts if p["id"] in keep]
    th = (read(DATA / "thresholds.json", {}) or {}).get("ai_panel", {})
    engines = a.engines.split(",") if a.engines else th.get("engines") or ["claude:sonnet"]
    today = a.today or dt.date.today().isoformat()
    state = Path(a.state) if a.state else ledger_mod.home() / a.project
    out = Path(a.out) if a.out else state / "panel" / f"{today}.json"

    jobs = {(p["id"], e): p["prompt"] for p in prompts for e in engines}
    answers = {}
    with cf.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futs = {pool.submit(ask, e, text, a.timeout): (pid, e) for (pid, e), text in jobs.items()}
        for f in cf.as_completed(futs):
            answers[futs[f]] = f.result()

    results, base_ok = [], True
    for p in prompts:
        per = {}
        for e in engines:
            text, err = answers[(p["id"], e)]
            per[e] = {**judge(text, site), "error": err} if text else {"cited": None, "mentioned": None, "rank": None,
                                                                       "competitors": [], "error": err}
        base = per[engines[0]]
        if base["cited"] is None:
            base_ok = False
        results.append({"id": p["id"], "cited": base["cited"], "mentioned": base["mentioned"], "rank": base["rank"],
                        "competitors": base["competitors"], "engines": per})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"date": today, "engines": engines, "results": results}, ensure_ascii=False, indent=1))
    for e in engines:
        rows = [r["engines"][e] for r in results]
        ok = [x for x in rows if x["cited"] is not None]
        errs = sorted({x["error"] for x in rows if x["error"]})
        print(f"{e}: cited {sum(1 for x in ok if x['cited'])}/{len(ok)} answered, "
              f"mentioned {sum(1 for x in ok if x['mentioned'])}" + (f"; {'; '.join(errs)[:300]}" if errs else ""))
    print(f"written {out}")
    return 0 if base_ok else 1


if __name__ == "__main__":
    sys.exit(main())
