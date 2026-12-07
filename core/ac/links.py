"""Check new Markdown destinations against the complete proposed pages, offline."""
from html import unescape
import re
from urllib.parse import unquote

from . import paths


# Inline links (including images) and reference definitions. Angle brackets
# allow spaces. A title after the destination is irrelevant for resolution.
_DEST = re.compile(r'(?:\]\(|^ {0,3}\[[^\]\n]+\]:)\s*(?:<([^>\n]*)>|((?:[^\s()]|\([^()\s]*\))+))'
                   r'|<([A-Za-z][A-Za-z0-9+.-]*:[^<>\s]*)>', re.M)
_QUOTE = re.compile(r'^(?: {0,3}>[ \t]?)+')
_CODE = re.compile(r'(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)', re.S)
_SETEXT = re.compile(r'^ {0,3}(?:=+|-+)[ \t]*$')
_BLOCK = re.compile(r'^ {0,3}(?:>|<[A-Za-z!/?]|\[[^\]]+\]:|#{1,6}(?:[ \t]|$)'
                    r'|(?:[-+*]|[0-9]{1,9}[.)])(?:[ \t]|$)|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})')


def _ends_fence(mark, fence):
    return (mark and mark[1][0] == fence[0] and len(mark[1]) >= len(fence)
            and not mark[2].strip())


def _starts_fence(mark):
    return mark and (mark[1][0] == "~" or "`" not in mark[2])


def _destinations(text):
    from .records import _FENCE

    prose = []
    fence = None
    depth = 0

    def flush():
        # Inline code can span lines, but never separate paragraphs.
        for match in _DEST.finditer(_CODE.sub("", "\n".join(prose))):
            yield unescape(match[1] or match[2] or match[3] or "")
        prose.clear()

    for line in text.splitlines():
        quote = _QUOTE.match(line)
        level = quote[0].count(">") if quote else 0
        if fence and level > depth:
            # Extra quote markers inside a fence are literal code.
            continue
        if level != depth:
            yield from flush()
            depth, fence = level, None
        if quote:
            line = line[quote.end():]
        mark = _FENCE.match(line)
        if fence:
            if _ends_fence(mark, fence):
                fence = None
        elif _starts_fence(mark):
            yield from flush()
            fence = mark[1]
        elif not line.strip():
            yield from flush()
        else:
            prose.append(line)
    yield from flush()


def _titles(lines):
    from .records import _FENCE, _headings

    # Keep ATX spelling and fenced-block handling consistent with locators.
    atx = {number: heading.split(" ", 1)[1] for number, _, heading in _headings(lines)}
    paragraph = []
    fence = None
    for number, line in enumerate(lines):
        mark = _FENCE.match(line)
        if fence:
            if _ends_fence(mark, fence):
                fence = None
        elif _starts_fence(mark):
            paragraph.clear()
            fence = mark[1]
        elif number in atx:
            paragraph.clear()
            yield atx[number]
        elif _SETEXT.fullmatch(line):
            if paragraph:
                yield " ".join(paragraph)
                paragraph.clear()
        elif not line.strip() or _BLOCK.match(line):
            paragraph.clear()
        elif paragraph or not line.startswith(("    ", "\t")):
            paragraph.append(line.strip())


def _anchors(raw):
    used = set()
    for title in _titles(raw.decode("utf-8-sig").splitlines()):
        title = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', title)
        title = re.sub(r'(?<!\w)(_+)([^\n]+?)\1(?!\w)', r'\2', title)
        base = re.sub(r'[^\w -]', '', unescape(title).lower()).replace(" ", "-")
        slug = base
        suffix = 0
        while slug in used:
            suffix += 1
            slug = f"{base}-{suffix}"
        used.add(slug)
    return used


def _target(source, destination):
    path, _, fragment = destination.partition("#")
    path = unquote(path.partition("?")[0], errors="strict")
    fragment = unquote(fragment, errors="strict")
    if not path:
        return source, fragment
    parts = paths.parts(source)[:-1]
    for part in path.split("/"):
        if part == "..":
            if not parts:
                raise ValueError
            parts.pop()
        elif part != ".":
            # Check before collapsing, including empty (absolute) components.
            parts.extend(paths.parts(part))
    return "/".join(parts), fragment


def validate(ctx, additions, future):
    from .records import SchemaError

    anchors = {}
    navigation = {}
    for i, addition in enumerate(additions):
        source = addition["path"]
        for field in ("heading", "text"):
            for number, dest in enumerate(_destinations(addition[field]), 1):
                if re.match(r"^(?:https?://|mailto:)", dest, re.I):
                    continue
                try:
                    target, fragment = _target(source, dest)
                    # append_sections already checked access for future files.
                    raw = future[target] if target in future else paths.read_bytes(ctx, target)
                    if fragment:
                        if target not in anchors:
                            anchors[target] = _anchors(raw)
                        if fragment not in anchors[target]:
                            raise ValueError
                except (ValueError, OSError):
                    raise SchemaError(f"/additions/{i}/{field}",
                                      f"Link {number}. Check the relative path to a readable "
                                      "file and the heading anchor. If the anchor is unknown, give "
                                      "the path and exact heading as plain text.",
                                      "invalid_link") from None
                if addition.get("purpose") == "navigation":
                    section = "## " + addition["heading"]
                    navigation.setdefault(source, {}).setdefault(section, set()).add(target)
    return navigation
