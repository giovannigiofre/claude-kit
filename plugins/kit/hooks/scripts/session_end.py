#!/usr/bin/env python3
"""SessionEnd: count the owner's corrections in the session (corrections.py); then, once
distill.EVENTS_TO_RUN lessons events are pending for this repo, run the distiller (distill.py) in a detached process, so the session ends without waiting. Silent. A
project that has not opted in (kitlib.load_config) does nothing, but an Orca bot's chat (its folder
~/.orca/bots/<name>) still has its corrections counted. Standard library only.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402


def main():
    data = kitlib.read_input()
    root = kitlib.project_root(data)
    config, _ = kitlib.load_config(root)
    if config is None:
        try:  # an Orca bot's chat (~/.orca/bots/<name>): no kit.json, but the owner's words count
            import lessons
            if lessons.bot_name(data.get("cwd") or root):
                import corrections
                corrections.capture(data)
        except Exception:
            pass
        return 0
    try:
        import corrections
        corrections.capture(data)  # before the distiller counts what is pending
    except Exception:
        pass
    try:
        import distill
        if distill.pending(root) >= distill.EVENTS_TO_RUN:
            distill.spawn(root)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
