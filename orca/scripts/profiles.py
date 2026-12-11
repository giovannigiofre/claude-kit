#!/usr/bin/env python3
"""Which agent, model and effort an Orca project bot gives each role, from one table.

Five role slots (coder_default, coder_heavy, goldfish_critic, goldfish_lead, verifier) are filled
by a preset in profiles.json (beside this script's folder: `orca/profiles.json` in the kit,
`~/.local/share/claude-kit/profiles.json` once installed; KIT_ORCA_PROFILES overrides). A project
picks another preset, or overrides single roles, in its own gitignored kit.json:

    {"orca": {"profile": "neon-verifier", "models": {"coder_default": {"model": "opus"}}}}

The verifier alone is also switched per project in its untracked CLAUDE.local.md, like the DeepSeek
coder: `outside_verifier.py on` writes a kit-verifier block naming a preset, and this project's
verifier comes from that preset. Precedence for the verifier: --profile, kit.json orca.models.verifier,
the CLAUDE.local.md switch, kit.json orca.profile, the default. An entry may carry `by_risk`
({"medium": {"model": ...}}): `--risk` picks that variant (gemini-4-neon-high for medium or high).

kit.json is read from the checkout (`.claude/kit.json`, else `kit.json`), else from its main
checkout, as the kit's hooks do. An unknown preset or role exits 2 with the names that exist.

    python3 profiles.py --role verifier --repo .            -> --agent claude --model opus --effort medium
    python3 profiles.py --role verifier --repo . --json     -> the resolved entry, with fallback and source
    python3 profiles.py --role verifier --repo . --risk high -> the verifier for a high-risk change
    python3 profiles.py --list                              -> presets and roles

Standard library only; no network, no tokens.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_JSON = (".claude/kit.json", "kit.json")
ANTIGRAVITY_AGENTS = ("antigravity", "agy")
RISKS = ("low", "medium", "high")
SWITCH_START, SWITCH_END, SWITCH_DEFAULT = "<!-- kit-verifier:start -->", "<!-- kit-verifier:end -->", "neon-verifier"
SWITCH_PROFILE = re.compile(r"^kit-verifier-profile:\s*([\w.-]+)\s*$", re.M)
THIRD_PARTY_MODEL = re.compile(r"^(?:claude|gpt|sonnet|opus|haiku)(?:[-_.]|\b)", re.I)


class ProfileError(Exception):
    pass


def validate_entry(entry, context=""):
    """Validate an agent/model/effort entry (and its fallback). Antigravity/agy must run Gemini
    models (e.g. gemini-4-neon-medium), never third-party claude-* or gpt-* models."""
    agent = str(entry.get("agent") or "").strip().lower()
    model = str(entry.get("model") or "").strip()
    where = f"{context}: " if context else ""
    if agent in ANTIGRAVITY_AGENTS:
        if THIRD_PARTY_MODEL.match(model) or not model.lower().startswith("gemini"):
            raise ProfileError(
                f"{where}agent `{entry.get('agent')}` only runs Gemini models (e.g. gemini-4-neon-medium), "
                f"not `{model}` (never claude-* or gpt-* on Antigravity; use --agent claude for Claude)"
            )
    fb = entry.get("fallback")
    if isinstance(fb, dict):
        validate_entry(fb, f"{context} fallback" if context else "fallback")
    for risk, over in (entry.get("by_risk") or {}).items():
        if risk not in RISKS or not isinstance(over, dict):
            raise ProfileError(f"{where}by_risk names `{risk}` (risks: {', '.join(RISKS)})")
        validate_entry({**{k: v for k, v in entry.items() if k != "by_risk"}, **over}, f"{context} by_risk.{risk}")


def normalize_agent(agent):
    a = str(agent or "").strip().lower()
    return "antigravity" if a == "agy" else a


def apply_risk(entry, risk):
    """`entry` with its by_risk variant for `risk` laid over it (fallback kept)."""
    over = (entry.get("by_risk") or {}).get(risk) if risk else None
    if risk and risk not in RISKS:
        raise ProfileError(f"unknown risk `{risk}` (risks: {', '.join(RISKS)})")
    if isinstance(over, dict):
        entry.update(over)
    if risk:
        entry["risk"] = risk
    return entry


def profiles_file():
    return Path(os.environ.get("KIT_ORCA_PROFILES") or HERE.parent / "profiles.json")


def load_profiles(path=None):
    path = Path(path) if path else profiles_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise ProfileError(f"cannot read profiles file {path}: {e.strerror or e}")
    except ValueError as e:
        raise ProfileError(f"profiles file {path} is not valid JSON: {e}")
    if not isinstance(data.get("presets"), dict) or not data["presets"]:
        raise ProfileError(f"profiles file {path} has no presets")
    if not isinstance(data.get("roles"), list) or not data["roles"]:
        raise ProfileError(f"profiles file {path} has no roles")
    return data


def main_checkout(repo):
    """The main checkout of the git repo at `repo` (itself when it is one), else None."""
    try:
        out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    common = out.stdout.strip()
    if out.returncode != 0 or not common:
        return None
    common = Path(common)
    return common.parent if common.name == ".git" else None


def kit_config(repo):
    """(config dict, path) of the kit.json that applies to `repo`, else ({}, None). A kit.json that
    does not parse raises ProfileError: a silent default would hide the project's choice."""
    if not repo:
        return {}, None
    repo = Path(repo).resolve()
    roots = [repo]
    main = main_checkout(repo)
    if main and main.resolve() != repo:
        roots.append(main.resolve())
    for root in roots:
        for rel in KIT_JSON:
            path = root / rel
            if path.is_file():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as e:
                    raise ProfileError(f"{path} is not valid JSON: {e}")
                return (data if isinstance(data, dict) else {}), path
    return {}, None


def switched_profile(repo):
    """The preset the kit-verifier block of the project's CLAUDE.local.md names (the checkout's,
    else its main checkout's), else None."""
    if not repo:
        return None
    repo = Path(repo).resolve()
    main = main_checkout(repo)
    for root in [repo] + ([main.resolve()] if main and main.resolve() != repo else []):
        try:
            text = (root / "CLAUDE.local.md").read_text(encoding="utf-8")
        except OSError:
            continue
        block = re.search(re.escape(SWITCH_START) + r"(.*?)" + re.escape(SWITCH_END), text, re.S)
        if block:
            m = SWITCH_PROFILE.search(block.group(1))
            return m.group(1) if m else SWITCH_DEFAULT
    return None


def preset(data, name, seen=()):
    """The preset `name` with its `extends` chain applied, role -> entry."""
    presets = data["presets"]
    if name not in presets:
        raise ProfileError(f"unknown profile `{name}` (profiles: {', '.join(sorted(presets))})")
    if name in seen:
        raise ProfileError(f"profile `{name}` extends itself ({' -> '.join(seen + (name,))})")
    body = presets[name]
    base = preset(data, body["extends"], seen + (name,)) if body.get("extends") else {}
    out = dict(base)
    for role, entry in body.items():
        if role != "extends":
            out[role] = dict(entry)
            validate_entry(out[role], f"profile `{name}` role `{role}`")
    return out


def resolve(role, repo=None, profile=None, profiles_path=None, risk=None):
    """The entry for `role`: agent, model, effort, maybe fallback and command, plus `profile` and
    `source` (where the choice came from), with its `risk` variant applied. Raises ProfileError on
    an unknown profile, role or risk."""
    data = load_profiles(profiles_path)
    roles = data["roles"]
    if role not in roles:
        raise ProfileError(f"unknown role `{role}` (roles: {', '.join(roles)})")
    config, cfg_path = kit_config(repo)
    orca = config.get("orca") if isinstance(config.get("orca"), dict) else {}
    name = profile or orca.get("profile") or data.get("default") or "claude-default"
    source = "--profile" if profile else (f"{cfg_path} orca.profile" if orca.get("profile") else "default")
    models = orca.get("models") if isinstance(orca.get("models"), dict) else {}
    switched = switched_profile(repo) if role == "verifier" and not profile and "verifier" not in models else None
    if switched:
        name, source = switched, "CLAUDE.local.md kit-verifier"
    table = preset(data, name)
    for key in models:
        if key not in roles:
            raise ProfileError(f"{cfg_path}: orca.models names unknown role `{key}` (roles: {', '.join(roles)})")
    entry = dict(table.get(role) or {})
    over = models.get(role)
    if isinstance(over, (str, dict)) and over:
        entry.pop("by_risk", None)
    if isinstance(over, str):
        over = {"model": over}
    if isinstance(over, dict) and over:
        entry.update(over)
        source = f"{cfg_path} orca.models.{role}"
    missing = [k for k in ("agent", "model", "effort") if not entry.get(k)]
    if missing:
        raise ProfileError(f"profile `{name}` gives role `{role}` no {', '.join(missing)}")
    validate_entry(entry, f"{source} ({role})")
    apply_risk(entry, risk)
    entry["role"], entry["profile"], entry["source"] = role, name, source
    return entry


def flags(entry):
    return f"--agent {entry['agent']} --model {entry['model']} --effort {entry['effort']}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Resolve agent/model/effort for an Orca role.")
    ap.add_argument("--role")
    ap.add_argument("--repo", default=None, help="the target project's checkout (reads its kit.json)")
    ap.add_argument("--profile", default=None, help="a preset name, over kit.json's")
    ap.add_argument("--risk", choices=RISKS, default=None, help="the change's risk, for a by_risk variant")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--list", action="store_true", help="list presets and roles")
    args = ap.parse_args(argv)
    try:
        if args.list:
            data = load_profiles()
            listing = {"default": data.get("default"), "roles": data["roles"],
                       "presets": {n: preset(data, n) for n in sorted(data["presets"])}}
            if args.json:
                print(json.dumps(listing, indent=2))
            else:
                print(f"roles: {', '.join(data['roles'])}")
                for n, table in listing["presets"].items():
                    print(f"{n}{' (default)' if n == listing['default'] else ''}:")
                    for r in data["roles"]:
                        if r in table:
                            print(f"  {r}: {flags(table[r])}")
            return 0
        if not args.role:
            print("profiles: --role is required (or --list)", file=sys.stderr)
            return 2
        entry = resolve(args.role, args.repo, args.profile, risk=args.risk)
    except ProfileError as e:
        print(f"profiles: {e}", file=sys.stderr)
        return 2
    print(json.dumps(entry, indent=2) if args.json else flags(entry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
