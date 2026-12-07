"""Build a reproducible local release from validated skill sources."""
import argparse
from collections import deque
from html.parser import HTMLParser
from itertools import chain
import json
from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from core.ac.links import _CODE, _anchors, _destinations, _target
from core.ac.paths import key, parts, windows_name
from tools.check_links import prose_lines
from tools.methods import _ENTRIES, _child, catalog, closure

MANIFESTS = {
    'plugin': 'plugin/plugin.json',
    'codex': 'plugin/.codex-plugin/plugin.json',
    'claude': 'plugin/.claude-plugin/plugin.json',
    'marketplace': '.agents/plugins/marketplace.json',
    'claude-marketplace': '.claude-plugin/marketplace.json',
}
CLI_REFERENCE = "references/cli.md"
LIBRARY_INDEX = "references/library/index.json"
SKILL_DOCUMENT = "SKILL.md"
RUNTIME = "scripts/ac.pyz"
_SKILL_HEADER = re.compile(r"\A---[ \t]*\n(.+?)\n---[ \t]*(?:\n|\Z)", re.S)
_COMMENT_OR_CODE = re.compile(_CODE.pattern + r"|(?P<comment><!--.*?(?:-->|$))", re.S)
_BLOCK_LINE = re.compile(r" {0,3}(?:#{1,6}(?:[ \t]|$)|[-=]+[ \t]*$)")
_SETEXT = re.compile(
    r"^ {0,3}(?P<title>(?!(?:#{1,6}(?:[ \t]|$)|(?:[-*+]|\d+[.)])[ \t]|<|[-=]+[ \t]*$))\S[^\n]*)"
    r"\n {0,3}(?P<underline>=+|-+)[ \t]*$",
    re.M,
)


def _portable_layout(files):
    """Map files and their parent directories by their canonical path."""
    layout = {}
    for name in files:
        names = name.split("/")
        for depth in range(1, len(names) + 1):
            relative = "/".join(names[:depth])
            entry = relative, depth < len(names)
            previous = layout.setdefault(key(relative), entry)
            if previous != entry:
                raise ValueError(f"Colliding package paths: {previous[0]} and {relative}")
    return layout


def _skill_documents():
    root = _child(ROOT, "skills", directory=True)
    found = False
    for candidate in sorted(root.iterdir()):
        name = candidate.name
        if not key(name).startswith("analytics-"):
            continue
        action = name.removeprefix("analytics-")
        if action not in _ENTRIES:
            raise ValueError(f"Unknown skill: {name}")
        skill = _child(root, name, directory=True)
        document = _child(skill, SKILL_DOCUMENT).read_bytes()
        text = document.decode("utf-8-sig").replace("\r\n", "\n")
        frontmatter = _SKILL_HEADER.match(text)
        header = frontmatter[1] if frontmatter else ""
        names = re.findall(r"^name:[ \t]*(.*)$", header, re.M)
        descriptions = re.findall(r"^description:[ \t]*(.*)$", header, re.M)
        if names != [name] or len(descriptions) != 1 or not descriptions[0].strip():
            raise ValueError(f"Invalid skill frontmatter: {skill / SKILL_DOCUMENT}")
        found = True
        yield action, skill.name, document
    if not found:
        raise ValueError("No installable skill sources")


def _reference_source(relative):
    if relative == CLI_REFERENCE:
        return _child(_child(ROOT, "docs", directory=True), "cli.md")
    names = parts(relative)[1:]
    folder = _child(ROOT, "methods", directory=True)
    for name in names[:-1]:
        folder = _child(folder, name, directory=True)
    return _child(folder, names[-1])


def _visible_prose(text):
    lines = []
    boundary = True
    previous_line = 0
    for number, line in prose_lines(text, quote_aware=True):
        if number > previous_line + 1:
            lines.append("")
            boundary = True
        previous_line = number
        if boundary and line.expandtabs(4).startswith("    "):
            continue
        lines.append(line)
        boundary = not line.strip() or bool(_BLOCK_LINE.match(line))

    def remove_comment(match):
        return "\n" * match[0].count("\n") if match["comment"] else match[0]

    return _COMMENT_OR_CODE.sub(remove_comment, "\n".join(lines))


def _prose_anchors(prose):
    def heading(match):
        marker = "#" if match["underline"].startswith("=") else "##"
        return f"{marker} {match['title']}"

    return _anchors(_SETEXT.sub(heading, prose).encode("utf-8"))


class _PageHTML(HTMLParser):
    """Recognize href, src, id and legacy named anchors in Markdown prose."""

    def __init__(self, name, prose):
        super().__init__()
        self.name = name
        self.destinations = []
        self.anchors = set()
        for paragraph in re.split(r"(\n[ \t]*\n)", prose):
            self.feed(_CODE.sub("", paragraph))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "base":
            raise ValueError(f"Unsupported HTML base element in {self.name}")
        for attribute, value in attrs:
            if attribute in {"action", "cite", "formaction", "ping", "poster", "srcset", "xlink:href"} or (
                tag == "object" and attribute == "data"
            ):
                raise ValueError(f"Unsupported HTML link attribute {attribute} in {self.name}")
            if value and attribute in {"href", "src"}:
                self.destinations.append(value.strip())
            if value and (attribute == "id" or (tag == "a" and attribute == "name")):
                self.anchors.add(value)


def _relative_targets(name, destinations):
    for href in destinations:
        if re.match(r"^https?://", href, re.I):
            continue
        try:
            target, fragment = _target(name, href)
            for part in parts(target):
                windows_name(part)
        except ValueError as error:
            raise ValueError(f"Unsafe reference in {name}: {href}") from error
        yield href, target, fragment


def _skill_files(document, index, methods, action):
    selected = closure(index, [method["id"] for method in index["methods"]
                               if action in method["entries"]])
    rows = [methods[method_id] for method_id in selected]
    data = {
        SKILL_DOCUMENT: document,
        LIBRARY_INDEX: (json.dumps({"version": index["version"], "methods": rows},
                                   ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"),
    }
    for method in rows:
        path = "references/" + method["path"]
        data[path] = _reference_source(path).read_bytes()

    pending = deque(name for name in data if name.endswith(".md"))
    prose_by_page = {}
    required_anchors = []
    while pending:
        name = pending.popleft()
        text = data[name].decode("utf-8-sig")
        if name == SKILL_DOCUMENT:
            text = _SKILL_HEADER.sub("", text.replace("\r\n", "\n"), count=1)
        prose = _visible_prose(text)
        page = _PageHTML(name, prose)
        prose_by_page[name] = prose, page.anchors
        destinations = chain(_destinations(text), page.destinations)
        targets = list(_relative_targets(name, destinations))
        if name == SKILL_DOCUMENT and not any(target == CLI_REFERENCE for _, target, _ in targets):
            raise ValueError(f"Missing CLI reference in analytics-{action}/{name}")
        for href, target, fragment in targets:
            if fragment:
                required_anchors.append((name, href, target, fragment))
            if target in data or target == RUNTIME:
                continue
            path = Path(target)
            # Library guides can enter a skill only through the catalog closure.
            if (not target.startswith("references/") or key(path.parts[1]) == "library"
                    or path.suffix not in (".md", ".json")):
                raise ValueError(f"Unavailable reference in analytics-{action}/{name}: {href}")
            try:
                data[target] = _reference_source(target).read_bytes()
            except (OSError, ValueError) as error:
                raise ValueError(f"Invalid reference in analytics-{action}/{name}: {href}: {error}") from error
            if path.suffix == ".md":
                pending.append(target)
    anchors = {}
    for name, href, target, fragment in required_anchors:
        if target not in anchors:
            prose, custom = prose_by_page.get(target, ("", set()))
            anchors[target] = _prose_anchors(prose) | custom
        if fragment not in anchors[target]:
            raise ValueError(f"Missing anchor in analytics-{action}/{name}: {href}")
    _portable_layout([*data, RUNTIME])
    return data


def build(out: Path) -> None:
    index = catalog(ROOT)
    methods = {method["id"]: method for method in index["methods"]}
    skills = [(name, _skill_files(document, index, methods, action))
              for action, name, document in _skill_documents()]
    out.mkdir(parents=True, exist_ok=False)

    def put(relative, data):
        path = out / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    modules = '__init__ paths windows workspace records facts publish writer decisions index context runtime links cli'.split()
    with zipfile.ZipFile(out / 'ac.pyz', 'x') as app:
        for name in ['__main__.py', *('ac/' + mod + '.py' for mod in modules)]:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            app.writestr(info, (ROOT/'core'/name).read_bytes(),
                         compress_type=zipfile.ZIP_DEFLATED)
    for manifest, target in MANIFESTS.items():
        put(target, (ROOT/'packaging'/(manifest+'.json')).read_bytes())
    runtime = (out / 'ac.pyz').read_bytes()
    for name, files in skills:
        target = Path("plugin/skills") / name
        for relative, data in files.items():
            put(target / relative, data)
        put(target / RUNTIME, runtime)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    build(parser.parse_args().out)
