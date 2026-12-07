"""Check the Markdown link forms used here. Add --online to fetch HTTP targets."""
import argparse
from collections import Counter
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'\]\(\s*<?([^\s)>]+)|^\s*\[[^\]]+\]:\s*<?([^\s>]+)|(?:^|[\s<])(https?://[^\s>]+)')
_QUOTE = re.compile(r'^(?: {0,3}>[ \t]?)+')


def prose_lines(text, *, quote_aware=False):
    fence = None
    depth = 0
    for number, line in enumerate(text.splitlines(), 1):
        if quote_aware:
            quote = _QUOTE.match(line)
            level = quote[0].count(">") if quote else 0
            if fence and level > depth:
                continue
            if level != depth:
                depth, fence = level, None
            if quote:
                line = line[quote.end():]
        if fence:
            if re.fullmatch(re.escape(fence) + r'*\s*', line.strip()):
                fence = None
        elif match := re.match(r' {0,3}(`{3,}|~{3,})', line):
            fence = match[1]
        else:
            yield number, line


def lines(path):
    yield from prose_lines(path.read_text(encoding='utf-8-sig'))


def anchors(path):
    seen = Counter()
    for _, line in lines(path):
        if re.match(r'^#{1,6} ', line):
            slug = re.sub(r'[^\w -]', '', line.lstrip('# ').strip().lower()).replace(' ', '-')
            yield slug if not seen[slug] else f'{slug}-{seen[slug]}'
            seen[slug] += 1


def links(path):
    for number, line in lines(path):
        line = re.sub(r'(`+).*?\1', '', line)
        for match in LINK.finditer(line):
            yield number, match[1] or match[2] or match[3].rstrip('.,;)')


def resolve(root, source, href):
    url = urlsplit(href)
    if url.scheme or url.netloc:
        raise ValueError('unsupported URL')
    target = root if url.path.startswith('/') else source.parent
    if not url.path:
        target = source
    for part in Path(unquote(url.path).lstrip('/')).parts:
        if part == '..':
            target = target.parent
        elif part in {p.name for p in target.iterdir()}:
            target /= part
        else:
            raise ValueError('missing path or wrong case')
        target.resolve().relative_to(root)
    if url.fragment and unquote(url.fragment) not in anchors(target):
        raise ValueError('missing heading')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--online', action='store_true')
    args = parser.parse_args()
    docs = sorted(p for p in ROOT.rglob('*.md')
                  if not set(p.relative_to(ROOT).parts) & {'.git', '.venv', 'dist'})
    errors, remote, local = [], {}, 0
    for path in docs:
        for number, href in links(path):
            where = f'{path.relative_to(ROOT)}:{number} {href}'
            if href.startswith(('https://', 'http://')):
                remote.setdefault(href, where)
                continue
            local += 1
            try:
                resolve(ROOT, path, href)
            except (ValueError, OSError) as exc:
                errors.append(f'{where} ({exc})')
    if args.online:
        for href, where in remote.items():
            try:
                with urlopen(Request(href, headers={'User-Agent': 'Analytics-Context-link-check'}), timeout=30) as response:
                    response.read(1)
            except (ValueError, OSError) as exc:
                errors.append(f'{where} ({exc})')
    print(f'{len(docs)} Markdown files, {local} local links, {len(remote)} unique web URLs '
          f'({"requested" if args.online else "skipped offline"}), {len(errors)} errors')
    if errors:
        raise SystemExit('\n'.join(errors))


if __name__ == '__main__':
    main()
