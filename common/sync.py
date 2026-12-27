#!/usr/bin/env python3
"""Copy common/india.py and common/data.py into every trader-* skill folder.

Each skill must work when installed on its own (copied alone into a skills
directory), so the shared modules live next to each script. Edit them here,
then run:  python3 common/sync.py        (tests/test_repo.py checks the copies)
"""

import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHARED = ("india.py", "data.py")


def skill_dirs():
    return sorted(d for d in os.listdir(ROOT)
                  if d.startswith("trader-") and os.path.isfile(os.path.join(ROOT, d, "SKILL.md")))


def main():
    for d in skill_dirs():
        for f in SHARED:
            shutil.copyfile(os.path.join(HERE, f), os.path.join(ROOT, d, f))
        print("synced", d)


if __name__ == "__main__":
    main()
