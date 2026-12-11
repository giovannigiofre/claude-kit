#!/usr/bin/env python3
"""Single-command Orca worker launcher: resolves role profile, applies lean worker settings, and
launches `orca orchestration worker-start` with explicit `--agent` and `--model`.

    python3 worker_launch.py --repo <name_or_path> --role coder_default|coder_heavy|verifier
                             --item <n> --spec-file <path>
                             [--name <wt_name> | --worktree <existing_selector_or_path>]
                             [--task-title <text>] [--base-branch <ref>] [--profile <preset>]
                             [--risk low|medium|high] [--fallback <reason>] [--dry-run] [--json]

Guarantees:
  - Code-writing and verifier workers NEVER omit `--model` (resolved via profiles.py).
  - Normalizes `agy` -> `antigravity` when invoking `orca`, and omits `--effort` for `antigravity`
    (effort is encoded inside `gemini-4-neon-medium`); passes `--effort` for `claude`.
  - Applies `worker_settings.py apply` BEFORE starting the worker so Turn 1 starts slim.
  - `--risk` picks the role's by_risk variant (the Neon verifier: gemini-4-neon-high for medium or
    high risk). A role with a `fallback` whose agent is not ready (`outside_verifier.check`: quota
    spent, binary missing, signed out), or whose worker-start fails, starts on the fallback instead,
    with a copy of the spec that opens with a FALLBACK line, and says so. `--fallback <reason>`
    forces that (the lead's move when the first verifier gave no report in time).

Standard library only; no network, no tokens.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import outside_verifier  # noqa: E402
import profiles  # noqa: E402
import worker_settings  # noqa: E402

LAUNCH_ROLES = ("coder_default", "coder_heavy", "verifier")


normalize_orca_agent = profiles.normalize_agent


def fallback_entry(entry):
    fb = entry.get("fallback")
    if not isinstance(fb, dict):
        return None
    out = dict(fb)
    out.setdefault("effort", entry.get("effort"))
    for k in ("role", "profile", "source", "risk"):
        if k in entry:
            out[k] = entry[k]
    return out


def fallback_spec(spec_file, reason):
    """A copy of the spec beside it, opening with the FALLBACK line the report must carry."""
    src = Path(spec_file)
    dst = src.with_name(src.stem + ".fallback" + src.suffix)
    body = src.read_text(encoding="utf-8") if src.is_file() else ""
    dst.write_text(f"FALLBACK: {reason}. Put this line, as is, first in your report.\n\n{body}", encoding="utf-8")
    return str(dst)


def default_worktree_name(item):
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(item or "").strip()).strip("-") or "worker"
    return slug if slug.startswith("item-") else f"item-{slug}"


def build_create_cmd(repo, name, base_branch=None):
    cmd = ["orca", "worktree", "create", "--repo", str(repo), "--name", str(name)]
    if base_branch:
        cmd += ["--base-branch", base_branch]
    cmd += ["--setup", "inherit", "--json"]
    return cmd


def build_worker_start_cmd(item, worktree_selector, entry, spec_file, task_title=None):
    agent = normalize_orca_agent(entry["agent"])
    cmd = [
        "orca", "orchestration", "worker-start",
        "--environment", "local",
        "--item", str(item),
        "--worktree", str(worktree_selector),
        "--agent", agent,
        "--model", str(entry["model"]),
    ]
    if agent != "antigravity" and entry.get("effort"):
        cmd += ["--effort", str(entry["effort"])]
    if task_title:
        cmd += ["--task-title", task_title]
    cmd += ["--spec-file", str(spec_file)]
    return cmd


def parse_worktree_path(stdout):
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    candidates = []
    if isinstance(data.get("result"), dict):
        candidates.append(data["result"])
    candidates.append(data)
    for obj in candidates:
        for key in ("path", "worktreePath", "worktree_path", "dir"):
            if isinstance(obj.get(key), str) and obj[key].strip():
                return obj[key].strip()
        for nested_key in ("worktree", "workspace"):
            nested = obj.get(nested_key)
            if isinstance(nested, dict):
                for key in ("path", "worktreePath", "worktree_path", "dir"):
                    if isinstance(nested.get(key), str) and nested[key].strip():
                        return nested[key].strip()
    return None


def local_path_from_selector(selector):
    s = str(selector or "").strip()
    if s.startswith("path:"):
        return s[5:]
    if "/" in s or s.startswith(".") or Path(s).is_dir():
        return s
    return None


def resolve_repo_path(repo_arg, worktree_arg=None):
    """Resolve `--repo` (accepting `path:<dir>`, a local dir, `name:<slug>`, or bare `<slug>`)
    to a local checkout path for `profiles.py` and `worker_settings.py`."""
    raw = str(repo_arg or "").strip()
    stripped = raw[5:] if raw.startswith("path:") else raw
    if stripped and Path(stripped).is_dir():
        return str(Path(stripped).resolve())

    if worktree_arg:
        local_wt = local_path_from_selector(worktree_arg)
        if local_wt and Path(local_wt).is_dir():
            main = profiles.main_checkout(local_wt)
            return str(main.resolve()) if main else str(Path(local_wt).resolve())

    slug = raw[5:] if raw.startswith("name:") else raw
    if slug:
        try:
            r = subprocess.run(["orca", "repo", "list"], capture_output=True, text=True, timeout=10)
            if r.returncode == 0:
                for line in r.stdout.splitlines():
                    parts = line.split()
                    if len(parts) >= 2:
                        candidate = parts[-1]
                        if (parts[1] == slug or Path(candidate).name == slug) and Path(candidate).is_dir():
                            return str(Path(candidate).resolve())
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def launch(args, runner=subprocess.run, checker=outside_verifier.check):
    repo_path = resolve_repo_path(args.repo, args.worktree)
    entry = profiles.resolve(args.role, repo=repo_path, profile=args.profile, risk=getattr(args, "risk", None))
    spec_file = str(Path(args.spec_file).resolve()) if Path(args.spec_file).is_file() else args.spec_file
    fallback_reason = getattr(args, "fallback", None)
    fb = fallback_entry(entry)
    if not fallback_reason and fb and not args.dry_run:
        code, why = checker(entry)
        if code:
            fallback_reason = f"{entry['agent']}/{entry['model']} not ready: {why}"
    if fallback_reason and fb:
        entry, fb = fb, None
        if not args.dry_run:
            spec_file = fallback_spec(spec_file, fallback_reason)
    elif fallback_reason:
        raise RuntimeError(f"--fallback: role `{args.role}` has no fallback in profile `{entry.get('profile')}`")
    agent = normalize_orca_agent(entry["agent"])

    steps = []
    if not args.worktree:
        wt_name = args.name or default_worktree_name(args.item)
        create_cmd = build_create_cmd(args.repo, name=wt_name, base_branch=args.base_branch)
        if args.dry_run:
            wt_placeholder = "<new-worktree-path>"
            settings_cmd = [sys.executable, str(HERE / "worker_settings.py"), "apply", wt_placeholder, "--repo", str(args.repo)]
            start_cmd = build_worker_start_cmd(args.item, f"path:{wt_placeholder}", entry, spec_file, args.task_title)
            return {
                "ok": True,
                "dry_run": True,
                "role": args.role,
                "agent": agent,
                "model": entry["model"],
                "effort": None if agent == "antigravity" else entry.get("effort"),
                "profile": entry.get("profile"),
                "source": entry.get("source"),
                "fallback_reason": fallback_reason,
                "commands": [create_cmd, settings_cmd, start_cmd],
            }
        r_create = runner(create_cmd, capture_output=True, text=True, timeout=120)
        if r_create.returncode != 0:
            raise RuntimeError(f"orca worktree create failed (exit {r_create.returncode}): {(r_create.stderr or r_create.stdout).strip()}")
        wt_path = parse_worktree_path(r_create.stdout)
        if not wt_path:
            raise RuntimeError(f"could not parse worktree path from `orca worktree create --json`: {r_create.stdout[:200]}")
        steps.append({"step": "worktree_create", "path": wt_path})
        ws_res = worker_settings.apply_worker(wt_path, repo=repo_path, dry_run=False)
        steps.append({"step": "worker_settings", "settings_path": ws_res["settings_path"], "exclude": ws_res["exclude"]})
        selector = f"path:{wt_path}"
    else:
        local_wt = local_path_from_selector(args.worktree)
        selector = f"path:{Path(local_wt).resolve()}" if (local_wt and not str(args.worktree).startswith("path:") and Path(local_wt).is_dir()) else args.worktree
        if args.dry_run:
            cmds = []
            if local_wt:
                cmds.append([sys.executable, str(HERE / "worker_settings.py"), "apply", local_wt, "--repo", str(args.repo)])
            cmds.append(build_worker_start_cmd(args.item, selector, entry, spec_file, args.task_title))
            return {
                "ok": True,
                "dry_run": True,
                "role": args.role,
                "agent": agent,
                "model": entry["model"],
                "effort": None if agent == "antigravity" else entry.get("effort"),
                "profile": entry.get("profile"),
                "source": entry.get("source"),
                "fallback_reason": fallback_reason,
                "commands": cmds,
            }
        if local_wt and Path(local_wt).is_dir():
            ws_res = worker_settings.apply_worker(local_wt, repo=repo_path, dry_run=False)
            steps.append({"step": "worker_settings", "settings_path": ws_res["settings_path"], "exclude": ws_res["exclude"]})

    start_cmd = build_worker_start_cmd(args.item, selector, entry, spec_file, args.task_title)
    r_start = runner(start_cmd, capture_output=True, text=True, timeout=120)
    if r_start.returncode != 0 and fb:
        fallback_reason = (f"{entry['agent']}/{entry['model']} did not start (exit {r_start.returncode}): "
                           f"{(r_start.stderr or r_start.stdout).strip()[:160]}")
        steps.append({"step": "worker_start_failed", "agent": agent, "exit": r_start.returncode})
        entry, agent = fb, normalize_orca_agent(fb["agent"])
        spec_file = fallback_spec(spec_file, fallback_reason)
        start_cmd = build_worker_start_cmd(args.item, selector, entry, spec_file, args.task_title)
        r_start = runner(start_cmd, capture_output=True, text=True, timeout=120)
    if r_start.returncode != 0:
        raise RuntimeError(f"orca orchestration worker-start failed (exit {r_start.returncode}): {(r_start.stderr or r_start.stdout).strip()}")
    steps.append({"step": "worker_start", "stdout": r_start.stdout.strip()})
    return {
        "ok": True,
        "dry_run": False,
        "role": args.role,
        "agent": agent,
        "model": entry["model"],
        "effort": None if agent == "antigravity" else entry.get("effort"),
        "fallback_reason": fallback_reason,
        "worktree": selector,
        "steps": steps,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Launch an Orca worker with resolved profile and lean settings.")
    ap.add_argument("--repo", required=True, help="Repo name or path")
    ap.add_argument("--role", required=True, choices=LAUNCH_ROLES)
    ap.add_argument("--item", required=True, help="Orca item id/number")
    ap.add_argument("--spec-file", required=True, help="Path to worker spec file")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--name", help="New child worktree name")
    grp.add_argument("--worktree", help="Existing worktree selector or local path")
    ap.add_argument("--task-title", help="Optional task title")
    ap.add_argument("--base-branch", help="Optional base branch for new worktree")
    ap.add_argument("--profile", help="Optional profile preset override")
    ap.add_argument("--risk", choices=profiles.RISKS, help="the change's risk (picks a by_risk model)")
    ap.add_argument("--fallback", metavar="REASON", help="start the role's fallback, e.g. the first verifier gave no report")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        res = launch(args)
    except (OSError, ValueError, RuntimeError, profiles.ProfileError) as e:
        print(f"worker_launch: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, indent=2))
    elif res.get("dry_run"):
        print(f"worker_launch dry-run: role={res['role']} agent={res['agent']} model={res['model']}"
              + (f" effort={res['effort']}" if res.get("effort") else " (effort omitted)")
              + (f" FALLBACK: {res['fallback_reason']}" if res.get("fallback_reason") else ""))
        for cmd in res["commands"]:
            print("  " + " ".join(cmd))
    else:
        print(f"worker_launch: started {res['role']} ({res['agent']}/{res['model']}) in {res['worktree']}"
              + (f" - FALLBACK: {res['fallback_reason']}" if res.get("fallback_reason") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
