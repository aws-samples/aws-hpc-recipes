"""Keep code that several templates embed in sync with one source file.

Each entry in SNIPPETS names a source file under scripts/snippets/ and the
templates that embed it as the inline code of a resource (for example the
`Code.ZipFile` block of a Lambda function). The source file is the only copy
you edit.

    python -m scripts.sync_snippets          # rewrite the embedded copies
    python -m scripts.sync_snippets --check  # exit 1 if any copy differs

The --check form runs in `make validate`.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNIPPET_DIR = ROOT / "scripts" / "snippets"

# The first two comment lines of a snippet file describe the file itself and
# are not copied into templates.
HEADER_LINES = 2

SNIPPETS = [
    {
        "source": "pcs_ami_lookup.py",
        "resource": "PcsAMILookupFn",
        "block_key": "ZipFile",
        "templates": [
            "recipes/pcs/getting_started/assets/cluster.yaml",
            "recipes/pcs/getting_started/assets/cluster-byovpc.yaml",
            "recipes/pcs/try_amd/assets/cluster.cfn.yaml",
            "recipes/pcs/try_graviton/assets/cluster.cfn.yaml",
            "recipes/pcs/rest_api_cognito/assets/cluster.yaml",
        ],
    },
]


def snippet_lines(source):
    lines = (SNIPPET_DIR / source).read_text().splitlines()
    return lines[HEADER_LINES:]


def find_block(lines, resource, block_key):
    """Return (start, end, indent) of the block scalar under resource.block_key.

    start is the first content line, end is one past the last content line.
    """
    res_re = re.compile(rf"^  {re.escape(resource)}:\s*$")
    try:
        res_idx = next(i for i, l in enumerate(lines) if res_re.match(l))
    except StopIteration:
        raise ValueError(f"resource {resource} not found")
    key_re = re.compile(rf"^(\s+){re.escape(block_key)}:\s*\|\s*$")
    for i in range(res_idx + 1, len(lines)):
        if re.match(r"^  \S", lines[i]):  # next resource: key not found
            break
        m = key_re.match(lines[i])
        if m:
            indent = len(m.group(1)) + 2
            end = i + 1
            while end < len(lines):
                line = lines[end]
                if line.strip() and (len(line) - len(line.lstrip())) < indent:
                    break
                end += 1
            # Trailing blank lines belong to the surrounding YAML, not the block.
            while end > i + 1 and not lines[end - 1].strip():
                end -= 1
            return i + 1, end, indent
    raise ValueError(f"{resource}.{block_key}: block not found")


def render(snippet, indent):
    pad = " " * indent
    body = list(snippet)
    while body and not body[-1].strip():
        body.pop()
    return [pad + l if l.strip() else "" for l in body]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report differences, change nothing")
    args = parser.parse_args()

    stale = []
    for spec in SNIPPETS:
        snippet = snippet_lines(spec["source"])
        for rel in spec["templates"]:
            path = ROOT / rel
            text = path.read_text()
            lines = text.splitlines()
            try:
                start, end, indent = find_block(lines, spec["resource"], spec["block_key"])
            except ValueError as e:
                print(f"ERROR {rel}: {e}")
                stale.append(rel)
                continue
            current = [l.rstrip() for l in lines[start:end]]
            wanted = render(snippet, indent)
            if current == wanted:
                continue
            stale.append(rel)
            if args.check:
                print(f"OUT OF SYNC {rel}: {spec['resource']}.{spec['block_key']} "
                      f"differs from scripts/snippets/{spec['source']}")
            else:
                new_lines = lines[:start] + wanted + lines[end:]
                path.write_text("\n".join(new_lines) + ("\n" if text.endswith("\n") else ""))
                print(f"updated {rel}")

    if args.check:
        if stale:
            print("Run: python -m scripts.sync_snippets")
            sys.exit(1)
        print(f"Snippet sync passed: {sum(len(s['templates']) for s in SNIPPETS)} embedded copies match.")


if __name__ == "__main__":
    main()
