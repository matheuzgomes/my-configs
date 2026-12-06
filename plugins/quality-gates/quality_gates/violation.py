"""The finding every gate returns."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Violation:
    """One finding of a gate, at a line of the edited file.

    The anchor names what the finding is about (a function's qualified name, a comment's text,
    the source of the flagged line) so that the finding keeps its identity when lines move.
    """

    path: str
    line: int
    rule: str
    message: str
    anchor: str

    @property
    def key(self) -> str:
        """Identity across edits: the line number moves, the anchor does not."""
        return "\x1f".join((self.path, self.rule, self.anchor))

    def render(self) -> str:
        """One line for Claude to act on."""
        return f"{self.path}:{self.line}: {self.rule}: {self.message}"


def render_all(violations: list[Violation]) -> str:
    """Every violation, one per line, in file and line order."""
    ordered = sorted(violations, key=lambda violation: (violation.path, violation.line, violation.rule))
    return "\n".join(violation.render() for violation in ordered)
