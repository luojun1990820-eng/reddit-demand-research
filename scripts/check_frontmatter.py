#!/usr/bin/env python3
"""Validate the SKILL.md frontmatter contract.

DSH silently drops a skill whose frontmatter is invalid, so a typo in `name`
looks exactly like "the skill does not exist". This check turns that silent
failure into a red CI job.

Rules enforced (see dsh-skill loader):
  - file starts with a YAML frontmatter block
  - `name` exists and matches ^[a-z0-9]+(-[a-z0-9]+)*$
  - `description` exists and is long enough to be useful in a catalog
"""

import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MIN_DESCRIPTION = 40


def main() -> int:
    path = Path(__file__).resolve().parent.parent / "SKILL.md"
    if not path.exists():
        print(f"FAIL  SKILL.md not found at {path}")
        return 1

    text = path.read_text(encoding="utf-8").lstrip("\ufeff")
    if not text.startswith("---"):
        print("FAIL  SKILL.md must start with YAML frontmatter")
        return 1

    parts = text.split("---", 2)
    if len(parts) < 3:
        print("FAIL  frontmatter is not closed with ---")
        return 1
    fm = parts[1]

    m = re.search(r"^name:\s*['\"]?([^'\"\n]+?)['\"]?\s*$", fm, re.M)
    if not m:
        print("FAIL  missing `name` in frontmatter")
        return 1
    name = m.group(1).strip()
    if not NAME_RE.fullmatch(name):
        print(f"FAIL  name is not kebab-case: {name!r}")
        return 1

    d = re.search(r"^description:\s*(.+)$", fm, re.M)
    if not d:
        print("FAIL  missing `description` in frontmatter")
        return 1
    desc = d.group(1).strip().strip("'\"")
    if len(desc) < MIN_DESCRIPTION:
        print(f"FAIL  description too short ({len(desc)} chars, need >= {MIN_DESCRIPTION})")
        return 1

    print(f"OK    name={name}")
    print(f"OK    description={len(desc)} chars")
    return 0


if __name__ == "__main__":
    sys.exit(main())
