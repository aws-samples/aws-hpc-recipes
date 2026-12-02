"""Show who owns a recipe before you change it.

Prints the authors in the recipe's metadata.yml and the commit count per git
author for the recipe directory. Ownership is the authors list plus who made
most of the commits; bulk changes by "update-schemas workflow" don't count.

    python -m scripts.recipe_owners pcs/byo_login
    python -m scripts.recipe_owners pcs/getting_started pcs/isolated_pcs
"""
import subprocess
import sys
from collections import Counter

import yaml

from . import utils

ROOT = utils.RECIPES.parent
BOTS = {"update-schemas workflow"}


def owners(recipe):
    path = utils.RECIPES / recipe
    if not (path / "metadata.yml").exists():
        raise SystemExit(f"no recipe at recipes/{recipe}")
    meta = yaml.safe_load((path / "metadata.yml").read_text()) or {}
    authors = meta.get("authors") or []
    log = subprocess.run(
        ["git", "log", "--format=%an", "--", str(path.relative_to(ROOT))],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    commits = Counter(a for a in log if a not in BOTS)
    return authors, commits


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for recipe in sys.argv[1:]:
        authors, commits = owners(recipe.strip("/").removeprefix("recipes/"))
        print(f"recipes/{recipe}")
        print(f"  metadata authors: {', '.join(map(str, authors)) or '(none)'}")
        for name, n in commits.most_common():
            print(f"  {n:4d}  {name}")


if __name__ == "__main__":
    main()
