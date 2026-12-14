"""The session start text: the plugin's rules, then the skills the main chat has already loaded."""

import sys
from pathlib import Path

PRELOADED: tuple[str, ...] = ("bonsai",)
HEADER: str = "\n# Skill harmless:{name}, already loaded: follow it, do not invoke it again\n\nIts files are in {root}/skills/{name}.\n\n"


def without_frontmatter(text: str) -> str:
    lines: list[str] = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return text
    closing: int | None = next((index for index, line in enumerate(lines) if index > 0 and line.strip() == "---"), None)
    return text if closing is None else "".join(lines[closing + 1 :])


def session_text(root: Path) -> str:
    rules: str = "".join(path.read_text(encoding="utf-8") for path in sorted((root / "rules").glob("*.md")))
    skills: list[str] = [
        HEADER.format(name=name, root=root) + without_frontmatter((root / "skills" / name / "SKILL.md").read_text(encoding="utf-8"))
        for name in PRELOADED
    ]
    return rules + "".join(skills)


def main() -> None:
    root: Path = Path(__file__).resolve().parent.parent
    sys.stdout.buffer.write(session_text(root).encode("utf-8"))


if __name__ == "__main__":
    main()
