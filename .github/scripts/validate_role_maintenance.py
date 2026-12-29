"""Strict check for repository-owner role registry maintenance PRs.

The workflow selects this only for the owner's same-repository
maintenance/roles-* branch. Contributor submission validation is unchanged.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess

SCHEMA = ".github/submission-schema.json"
HTML = "index.html"
README = "README.md"
SCRIPT = ".github/scripts/validate_role_maintenance.py"
WORKFLOW = ".github/workflows/validate-submission.yml"


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], encoding="utf-8")


def read(ref: str, path: str) -> str:
    return git("show", f"{ref}:{path}")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def mappings(html: str) -> tuple[dict[str, str], str]:
    block = re.search(r"    const CHARACTER_NAMES = \{\n(.*?)\n    \};", html, re.S)
    require(block is not None, "missing CHARACTER_NAMES")
    entries = re.findall(r"(?:([A-Za-z]\w*)|'([^']+)'):\s*'([^']+)'", block[1])
    names = {a or b: c for a, b, c in entries}
    require(len(names) == len(entries), "duplicate role in website")
    return names, html[:block.start(1)] + html[block.end(1):]


def docs_mappings(readme: str) -> dict[str, str]:
    start = readme.index("| 中文 | 英文 | 中文 | 英文 | 中文 | 英文 |")
    end = readme.index("\n\n>", start)
    entries = re.findall(r"\|\s*([^|\n]+?)\s*\|\s*`([^`]+)`\s*(?=\|)", readme[start:end])
    names = {key: cn.strip() for cn, key in entries}
    require(len(names) == len(entries), "duplicate role in README")
    return names


def validate(base: str, head: str) -> None:
    root = git("merge-base", base, head).strip()
    changes = [line.split("\t") for line in git("diff", "--name-status", "--no-renames", root, head).splitlines()]
    actual = {(status, path) for status, path in changes}
    normal = {("M", SCHEMA), ("M", HTML), ("M", README)}
    # Only the initial installation may add this checker and the workflow gate.
    before = set(git("ls-tree", "-r", "--name-only", root).splitlines())
    allowed = normal if SCRIPT in before else normal | {("A", SCRIPT), ("M", WORKFLOW)}
    require(actual == allowed, f"unexpected role maintenance paths: {actual ^ allowed}")
    previous = json.loads(read(root, SCHEMA))
    current = json.loads(read(head, SCHEMA))
    old_roles = previous.pop("roles")
    roles = current.pop("roles")
    require(previous == current, "schema fields apart from roles changed")
    require(len(roles) == len(set(roles)), "duplicate role")
    require(set(old_roles) < set(roles), "role maintenance must add roles without deleting any")
    require(all(re.fullmatch(r"[A-Za-z][A-Za-z0-9]*(?:[: ]+[A-Za-z0-9]+)*", role) for role in roles),
            "invalid role spelling")
    old_map, old_html = mappings(read(root, HTML))
    new_map, new_html = mappings(read(head, HTML))
    require(old_html == new_html, "website code outside CHARACTER_NAMES changed")
    require(set(new_map) == set(roles), "website/whitelist role set differs")
    require(all(new_map.get(key) == val for key, val in old_map.items()), "existing character mapping changed")
    require(docs_mappings(read(head, README)) == new_map, "README/website role mapping differs")
    index = json.loads(read(head, "teams.json"))
    for group in index["teams"]:
        for code in group["codes"]:
            require(set(code["members"]) <= set(roles), "published role missing from whitelist")
    print(f"Role maintenance verified: {len(old_roles)} -> {len(roles)}; existing mappings and published members preserved.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
    validate(args.base, args.head)


if __name__ == "__main__":
    main()
