"""Check that template excerpts in an AWS PCS User Guide page match the template.

The User Guide quotes recipe templates in <programlisting> blocks. Excerpts may
leave out lines with a line that holds only "[...]". Each run of lines between
elisions must appear in the template as consecutive lines, byte for byte apart
from trailing spaces.

    python -m scripts.check_doc_excerpts \
        --xml ~/workspaces/SkybridgeDocs/src/AWSSkybridgeDocs/latest/userguide/get-started-cfn-template-parts.xml \
        --template recipes/pcs/getting_started/assets/cluster.yaml

Exit status 1 means at least one excerpt chunk isn't in the template. For each
one, the script prints the nearest template line, so you can see what changed.
"""
import argparse
import difflib
import html
import re
import sys
from pathlib import Path

BLOCK_RE = re.compile(r"<programlisting[^>]*>(.*?)</programlisting>", re.S)
ELISION_RE = re.compile(r"^\s*\[\.\.\.\]\s*$")


def excerpt_chunks(xml_text):
    """Yield (block_number, xml_line, chunk_lines) for each run between elisions."""
    for n, m in enumerate(BLOCK_RE.finditer(xml_text), start=1):
        start_line = xml_text.count("\n", 0, m.start(1)) + 1
        body = html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))
        chunk, chunk_line = [], start_line
        for offset, line in enumerate(body.split("\n")):
            if ELISION_RE.match(line):
                yield n, chunk_line, chunk
                chunk, chunk_line = [], start_line + offset + 1
            else:
                chunk.append(line.rstrip())
        yield n, chunk_line, chunk


def trim(lines):
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def find(chunk, template):
    k = len(chunk)
    return any(template[i:i + k] == chunk for i in range(len(template) - k + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--xml", required=True, type=Path, help="User Guide page (Zonbook XML)")
    parser.add_argument("--template", required=True, type=Path, help="template the page quotes")
    args = parser.parse_args()

    template = [l.rstrip() for l in args.template.read_text().splitlines()]
    misses = 0
    checked = 0
    for block, xml_line, chunk in excerpt_chunks(args.xml.read_text()):
        chunk = trim(chunk)
        if not chunk:
            continue
        checked += 1
        if find(chunk, template):
            continue
        misses += 1
        print(f"MISMATCH block {block} (XML line {xml_line}): {len(chunk)} line(s) not found in {args.template}")
        for line in chunk:
            if line.strip() and line not in template:
                close = difflib.get_close_matches(line, template, n=1, cutoff=0.6)
                print(f"    excerpt : {line.strip()}")
                print(f"    template: {close[0].strip() if close else '(no similar line)'}")
                break
        else:
            print("    every line exists, but not in this order or not next to each other")
    if misses:
        print(f"{misses} of {checked} excerpt chunk(s) don't match the template.")
        sys.exit(1)
    print(f"All {checked} excerpt chunk(s) match the template.")


if __name__ == "__main__":
    main()
