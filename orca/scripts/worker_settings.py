#!/usr/bin/env python3
"""Manage lean `.claude/settings.local.json` for Orca worker worktrees and Orca bot folders.

    python3 worker_settings.py apply <worktree_path> [--repo <main_repo>] [--dry-run] [--json]
    python3 worker_settings.py bot-settings <bot_dir> [--dry-run] [--json]   (alias: bot-autocompact)

`apply` is strictly for Orca worker worktrees: it non-destructively merges
`disableClaudeAiConnectors: true` and disables unused plugins (while always preserving
`kit@claude-kit` and existing keys/permissions), honoring per-repo `kit.json` overrides under
`orca.keep_connectors` and `orca.keep_plugins`. It also appends `.claude/settings.local.json` to
the worktree's `git rev-parse --git-path info/exclude` if not already ignored.

`bot-settings` (old name `bot-autocompact`, still accepted) is for Orca bots (project bots,
Studio, Growth): it merges ONLY `promptCacheTtl: "1h"`, never touching connectors or plugins.
Bots compact at Claude Code's own default window ("auto"); an `autoCompactWindow` of exactly
OLD_BOT_WINDOW (the kit's old bot default) is removed, any other value is the owner's and stays.

Standard library only; no network, no tokens.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profiles  # noqa: E402

SETTINGS_REL = ".claude/settings.local.json"
DEFAULT_DISABLED_PLUGINS = (
    "swift-lsp@claude-plugins-official",
    "skill-creator@claude-plugins-official",
    "kit-llm@claude-kit",
    "kit-web-ops@claude-kit",
)
ALWAYS_PRESERVE_PLUGIN = "kit@claude-kit"


def load_json(path):
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot parse {path}: {e}")
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def read_orca_overrides(worktree, repo=None):
    """Read `orca` overrides from `<worktree>`'s kit.json, falling back to `--repo`'s kit.json."""
    for target in (worktree, repo):
        if not target:
            continue
        p = Path(target)
        if not p.is_dir():
            continue
        cfg, cfg_path = profiles.kit_config(p)
        if isinstance(cfg.get("orca"), dict) and cfg["orca"]:
            return cfg["orca"], str(cfg_path) if cfg_path else None
    return {}, None


def is_git_ignored(worktree, rel_path):
    try:
        r = subprocess.run(
            ["git", "-C", str(worktree), "check-ignore", "-q", rel_path],
            capture_output=True, text=True, timeout=15,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def ensure_git_exclude(worktree, rel_path=SETTINGS_REL, dry_run=False):
    """Append `rel_path` to `git -C <worktree> rev-parse --git-path info/exclude` if not already ignored."""
    try:
        r = subprocess.run(
            ["git", "-C", str(worktree), "rev-parse", "--git-path", "info/exclude"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"exclude_path": None, "action": "skipped (git unavailable)"}
    if r.returncode != 0 or not r.stdout.strip():
        return {"exclude_path": None, "action": "skipped (not a git worktree)"}

    raw = Path(r.stdout.strip())
    exclude_path = raw if raw.is_absolute() else (Path(worktree) / raw).resolve()

    if is_git_ignored(worktree, rel_path):
        return {"exclude_path": str(exclude_path), "action": "already_ignored"}

    existing_lines = []
    if exclude_path.is_file():
        existing_lines = exclude_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if any(ln.strip() == rel_path for ln in existing_lines):
        return {"exclude_path": str(exclude_path), "action": "already_excluded"}

    if dry_run:
        return {"exclude_path": str(exclude_path), "action": "would_append"}

    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    prefix = "\n" if existing_lines and not exclude_path.read_text(encoding="utf-8", errors="replace").endswith("\n") else ""
    with exclude_path.open("a", encoding="utf-8") as fh:
        fh.write(f"{prefix}{rel_path}\n")
    return {"exclude_path": str(exclude_path), "action": "appended"}


def apply_worker(worktree_path, repo=None, dry_run=False):
    wt = Path(worktree_path).resolve()
    if not wt.is_dir():
        raise ValueError(f"worktree path is not a directory: {wt}")
    settings_path = wt / SETTINGS_REL
    current = load_json(settings_path)
    merged = dict(current)

    overrides, cfg_source = read_orca_overrides(wt, repo)
    keep_connectors = bool(overrides.get("keep_connectors"))
    raw_keep = overrides.get("keep_plugins")
    keep_plugins = {str(x) for x in raw_keep} if isinstance(raw_keep, list) else set()
    keep_plugins.add(ALWAYS_PRESERVE_PLUGIN)

    if not keep_connectors:
        merged["disableClaudeAiConnectors"] = True

    plugins = dict(merged.get("enabledPlugins")) if isinstance(merged.get("enabledPlugins"), dict) else {}
    for plugin_id in DEFAULT_DISABLED_PLUGINS:
        if plugin_id not in keep_plugins:
            plugins[plugin_id] = False
    if plugins:
        merged["enabledPlugins"] = plugins

    changed = merged != current or not settings_path.is_file()
    if not dry_run and changed:
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")

    exclude_res = ensure_git_exclude(wt, SETTINGS_REL, dry_run=dry_run)
    return {
        "ok": True,
        "command": "apply",
        "dry_run": dry_run,
        "settings_path": str(settings_path),
        "changed": changed,
        "kit_config": cfg_source,
        "exclude": exclude_res,
        "settings": merged,
    }


OLD_BOT_WINDOW = 150000  # the kit's old bot window, removed so Claude Code's default applies


def apply_bot_settings(bot_dir, dry_run=False):
    bd = Path(bot_dir).resolve()
    if not bd.is_dir():
        raise ValueError(f"bot directory is not a directory: {bd}")
    settings_path = bd / SETTINGS_REL
    current = load_json(settings_path)
    merged = dict(current)
    if merged.get("autoCompactWindow") == OLD_BOT_WINDOW:
        del merged["autoCompactWindow"]
    merged["promptCacheTtl"] = "1h"

    changed = merged != current or not settings_path.is_file()
    if not dry_run and changed:
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "command": "bot-settings",
        "dry_run": dry_run,
        "settings_path": str(settings_path),
        "changed": changed,
        "settings": merged,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Configure lean Orca worker settings or Orca bot settings.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("apply", help="Apply lean worker settings to a worker worktree.")
    a.add_argument("worktree_path")
    a.add_argument("--repo", default=None, help="Main repo path (fallback for kit.json overrides)")
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--json", action="store_true")

    b = sub.add_parser("bot-settings", aliases=["bot-autocompact"],
                       help="Apply promptCacheTtl 1h to an Orca bot folder (and drop the kit's old 150000 window).")
    b.add_argument("bot_dir")
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "apply":
            res = apply_worker(args.worktree_path, repo=args.repo, dry_run=args.dry_run)
        else:
            res = apply_bot_settings(args.bot_dir, dry_run=args.dry_run)
    except (OSError, ValueError, profiles.ProfileError) as e:
        print(f"worker_settings: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        verb = "would update" if args.dry_run else ("updated" if res["changed"] else "unchanged")
        if args.cmd == "apply":
            print(f"worker_settings apply: {verb} {res['settings_path']} (exclude: {res['exclude']['action']})")
        else:
            print(f"worker_settings bot-settings: {verb} {res['settings_path']} (ttl=1h, Claude Code's own window)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
