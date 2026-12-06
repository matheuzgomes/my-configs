"""Every per-file gate, run on the lines a session changed in one Python file."""

from collections.abc import Callable
from pathlib import Path

from quality_gates import source
from quality_gates.cognitive import cognitive
from quality_gates.comments import comments
from quality_gates.integrity import integrity
from quality_gates.layers import layers
from quality_gates.lint import lint
from quality_gates.passthrough import passthrough
from quality_gates.violation import Violation

type Gate = Callable[[Path, str, str, frozenset[int]], list[Violation]]

GATES: tuple[Gate, ...] = (lint, cognitive, comments, passthrough, integrity, layers)
SYNTAX_RULE = "syntax"


def check(path: Path, before: str, after: str) -> list[Violation]:
    """Violations in the lines that changed from `before` to `after`.

    A file that does not parse blocks only when it parsed before the change: when neither parses, the
    interpreter is older than the file's syntax, and the gates cannot judge it.
    """
    changed = source.changed_lines(before, after)
    if not changed:
        return []
    broken = source.syntax_error(after)
    if broken is None:
        return [violation for gate in GATES for violation in gate(path, before, after, changed)]
    if source.syntax_error(before) is not None:
        return []
    message = f"the file does not parse ({broken.msg}): fix the syntax"
    return [Violation(str(path), broken.lineno or 1, SYNTAX_RULE, message, SYNTAX_RULE)]
