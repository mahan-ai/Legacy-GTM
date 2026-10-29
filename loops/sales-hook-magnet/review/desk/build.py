"""Build the Magnet Email Desk page: template.html + app.js + data.json, all
inline, into one self-contained HTML file. Offline; reads local files only.

    python3 loops/sales-hook-magnet/review/desk/build.py [--data FILE] [--out FILE]

Defaults: --data <this dir>/data.json (written by extract.py),
          --out  <this dir>/magnet-email-desk.html.

The page loads no script from anywhere and fetches nothing: build refuses to
write one that does ('<script src', 'fetch(', 'eval(', 'new Function').
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FORBIDDEN = ('<script src', 'fetch(', 'eval(', 'new Function')


def render(template: str, app: str, data: dict) -> str:
    """The page as one string. The data rides in a JSON <script> block, so
    '</' is escaped to keep a '</script>' inside an email from ending it."""
    blob = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')
    if template.count('/*DATA*/') != 1 or template.count('/*APP*/') != 1:
        raise ValueError('template.html must hold exactly one /*DATA*/ and one /*APP*/')
    # app first: the data may contain the text '/*APP*/', the app never holds '/*DATA*/'
    doc = template.replace('/*APP*/', app).replace('/*DATA*/', blob)
    bad = [b for b in FORBIDDEN if b in doc]
    if bad:
        raise ValueError(f'refusing to write a page that holds {bad}')
    return doc


def _arg(argv, flag, default):
    return argv[argv.index(flag) + 1] if flag in argv else default


def main(argv) -> int:
    if '-h' in argv or '--help' in argv:
        print(__doc__)
        return 0
    data_path = _arg(argv, '--data', os.path.join(HERE, 'data.json'))
    out = _arg(argv, '--out', os.path.join(HERE, 'magnet-email-desk.html'))
    with open(os.path.join(HERE, 'template.html'), encoding='utf-8') as f:
        template = f.read()
    with open(os.path.join(HERE, 'app.js'), encoding='utf-8') as f:
        app = f.read()
    with open(data_path, encoding='utf-8') as f:
        data = json.load(f)
    try:
        doc = render(template, app, data)
    except ValueError as e:
        print(f'BUILD REFUSED: {e}', file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(doc)
    for b in data.get('batches') or []:
        print(f"Batch {b.get('batch')} · {len(b.get('records') or [])} leads · built {b.get('built_at')} "
              f"· fingerprint set {b.get('set_hash_short')}")
    print('wrote', out, len(doc.encode('utf-8')), 'bytes')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
