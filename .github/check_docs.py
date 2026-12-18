"""Check Markdown structure and local links. Run from the repository root."""

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Git pathspecs with * also match subdirectories. Everything else requires full verification.
PATHS = (
    "README.md",
    "AGENTS.md",
    "docs/*.md",
    "ABOUT.md",
    "machines/README.md",
    "tooling/README.md",
)


def docs_only(base):
    if not re.fullmatch(r"[0-9a-f]{40}", base) or base == "0" * 40:
        return False
    other = [":(exclude)" + pattern for pattern in PATHS]
    diff = ["git", "diff", "--quiet", "--no-renames", base, "HEAD", "--"]
    changed = subprocess.run([*diff, "."]).returncode
    return changed == 1 and subprocess.run([*diff, ".", *other]).returncode == 0


def markdown_parser():
    from markdown_it import MarkdownIt

    return MarkdownIt().enable("table")


if sys.argv[1:2] == ["--scope"]:
    print("docs" if docs_only(sys.argv[2]) else "full")
    sys.exit(0)

markdown = markdown_parser()
files = subprocess.check_output(["git", "ls-files", "-z", "--", *PATHS]).decode().split("\0")
headings = {}
links = []
errors = []

for name in filter(None, files):
    path = Path(name)
    if path.is_symlink():
        errors.append(f"{path}: expected a Markdown file")
        continue
    source = path.read_text(encoding="utf-8")
    lines = source.split("\n")
    tokens = markdown.parse(source)
    if not any(t.type == "heading_open" for t in tokens):
        errors.append(f"{path}: missing heading")
    anchors = set()
    headings[path.resolve()] = anchors
    for i, token in enumerate(tokens):
        if token.type == "fence":
            last = lines[token.map[1] - 1].strip()
            if token.map[1] == token.map[0] + 1 or not last.startswith(token.markup) or last.strip(token.markup[0]):
                errors.append(f"{path}:{token.map[0] + 1}: unclosed code block")
        if token.type == "heading_open":
            title = "".join(t.content for t in tokens[i + 1].children)
            slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            anchors.add(slug)
        for child in token.children or ():
            if child.type in ("link_open", "image"):
                links.append((path, token.map[0] + 1, child.attrGet("href") or child.attrGet("src") or ""))

for path, line, href in links:
    url = urlsplit(href)
    if url.scheme or url.netloc:
        continue
    target = (path.parent / unquote(url.path) if url.path else path).resolve()
    if not target.is_relative_to(Path.cwd()) or not target.exists():
        errors.append(f"{path}:{line}: missing target {href}")
    elif url.fragment and target in headings and unquote(url.fragment) not in headings[target]:
        errors.append(f"{path}:{line}: missing heading {href}")

print(f"Checked {len(headings)} Markdown files and {len(links)} links (external URLs skipped).")
if errors:
    raise SystemExit("\n".join(errors))
