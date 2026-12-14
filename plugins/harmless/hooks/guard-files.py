"""PreToolUse hook for Read, Edit, Write, MultiEdit, NotebookEdit, Grep and Glob: denies secret file access and secret writes."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from guardlib.answer import guarded
    from guardlib.files import decide_files

    raise SystemExit(guarded(decide_files))
