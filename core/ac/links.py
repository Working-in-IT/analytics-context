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
            if (mark and mark[1][0] == fence[0] and len(mark[1]) >= len(fence)
                    and not mark[2].strip()):
                fence = None
        elif mark and (mark[1][0] == "~" or "`" not in mark[2]):
            yield from flush()
            fence = mark[1]
        elif not line.strip():
            yield from flush()
        else:
            prose.append(line)
    yield from flush()


def _anchors(raw):
    from .records import _headings

    used = set()
    for _, _, heading in _headings(raw.decode("utf-8-sig").splitlines()):
        title = heading.split(" ", 1)[1]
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
    for i, addition in enumerate(additions):
        for field in ("heading", "text"):
            for number, dest in enumerate(_destinations(addition[field]), 1):
                if re.match(r"^(?:https?://|mailto:)", dest, re.I):
                    continue
                try:
                    target, fragment = _target(addition["path"], dest)
                    # append_sections already checked access for future files.
                    raw = future[target] if target in future else paths.read_bytes(ctx, target)
                    if fragment:
                        if target not in anchors:
                            anchors[target] = _anchors(raw)
                        if fragment not in anchors[target]:
                            raise ValueError
                except (ValueError, OSError):
                    raise SchemaError(f"/additions/{i}/{field}",
                                      f"Ссылка {number}. Проверьте относительный путь к доступному "
                                      "файлу и якорь заголовка. Если якорь неизвестен, укажите "
                                      "путь и точный заголовок обычным текстом.",
                                      "invalid_link") from None
