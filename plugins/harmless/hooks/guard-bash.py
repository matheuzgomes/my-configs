"""PreToolUse hook for Bash: asks before a command loses work and denies secret reads and secret commits."""

if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))

    from guardlib.answer import guarded
    from guardlib.bash import decide_bash

    raise SystemExit(guarded(decide_bash))
