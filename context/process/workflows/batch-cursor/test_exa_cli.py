"""Offline tests for exa_cli.py's call logging (2026-10-14): one JSON line
per search/fetch call, appended to tools/research/runs/exa-calls-<UTC
date>.jsonl, never breaking the call and never writing the API key.

    python3 context/process/workflows/batch-cursor/test_exa_cli.py
"""
from __future__ import annotations

import glob
import importlib.util
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, f'{name}.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ec = load('exa_cli')

FAILURES: list[str] = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def has(label, text, needle):
    if needle not in text:
        FAILURES.append(f'{label}: {needle!r} not in {text!r}')


def log_lines(root: str) -> list[dict]:
    paths = sorted(glob.glob(os.path.join(root, 'tools', 'research', 'runs', 'exa-calls-*.jsonl')))
    out = []
    for p in paths:
        for ln in open(p):
            ln = ln.strip()
            if ln:
                out.append(json.loads(ln))
    return out


def fake_post(search_doc, contents_doc):
    """A stand-in for exa_cli.post() -- the one function that talks to the
    network -- so these tests never touch it."""
    def _post(path, body):
        return search_doc if path == '/search' else contents_doc
    return _post


def with_root(fn):
    """Runs fn(root) with exa_cli.ROOT and LOG_DIR pointed at a temp dir,
    then restores them -- keeps the test's log lines out of the real repo."""
    real_root, real_log_dir = ec.ROOT, ec.LOG_DIR
    with tempfile.TemporaryDirectory() as root:
        ec.ROOT, ec.LOG_DIR = root, os.path.join(root, 'tools', 'research', 'runs')
        try:
            fn(root)
        finally:
            ec.ROOT, ec.LOG_DIR = real_root, real_log_dir


# ------------------------------------------------------------------ tests

def test_search_logs_without_network():
    def body(root):
        real_post = ec.post
        ec.post = fake_post({'results': [{'title': 't', 'url': 'u'}],
                              'costDollars': {'total': 0.004, 'search': 0.004}}, {})
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ec.main(['search', 'Zillow 123 Main St', '--n', '5'])
            check('exit code', rc, 0)
        finally:
            ec.post = real_post
        lines = log_lines(root)
        check('one line logged', len(lines), 1)
        row = lines[0]
        check('kind', row['kind'], 'search')
        check('query', row['query'], 'Zillow 123 Main St')
        check('num_results requested', row['num_results'], 5)
        check('results returned', row['results'], 1)
        check('cost total', row['costDollars']['total'], 0.004)
        has('ts is UTC ISO-ish', row['ts'], 'T')
        has('ts ends in Z', row['ts'][-1], 'Z')
        check('no key field anywhere', any('key' in k.lower() for k in row), False)
    with_root(body)


def test_fetch_logs_urls_truncated():
    def body(root):
        real_post = ec.post
        ec.post = fake_post({}, {'results': [], 'costDollars': None})
        try:
            with redirect_stdout(io.StringIO()):
                ec.main(['fetch', 'https://example.com/' + 'x' * 400])
        finally:
            ec.post = real_post
        row = log_lines(root)[0]
        check('kind', row['kind'], 'fetch')
        check('urls truncated to 300 chars', len(row['urls']), 300)
        check('num_results = url count', row['num_results'], 1)
        check('results returned', row['results'], 0)
        check('null cost when absent', row['costDollars'], None)
    with_root(body)


def test_tags_included_only_when_set():
    def body(root):
        real_post, real_environ = ec.post, dict(os.environ)
        ec.post = fake_post({'results': [], 'costDollars': {'total': 0.0}}, {})
        os.environ['BATCH_LABEL'] = 'cursor-oct14a-b1'
        os.environ.pop('ROUND_LABEL', None)
        try:
            with redirect_stdout(io.StringIO()):
                ec.main(['search', 'q'])
        finally:
            ec.post = real_post
            os.environ.clear()
            os.environ.update(real_environ)
        row = log_lines(root)[0]
        check('tag present', row['tags'], {'BATCH_LABEL': 'cursor-oct14a-b1'})
    with_root(body)


def test_no_tags_when_unset():
    def body(root):
        real_post, real_environ = ec.post, dict(os.environ)
        ec.post = fake_post({'results': [], 'costDollars': None}, {})
        os.environ.pop('BATCH_LABEL', None)
        os.environ.pop('ROUND_LABEL', None)
        try:
            with redirect_stdout(io.StringIO()):
                ec.main(['search', 'q'])
        finally:
            ec.post = real_post
            os.environ.clear()
            os.environ.update(real_environ)
        row = log_lines(root)[0]
        check('no tags key', 'tags' in row, False)
    with_root(body)


def test_unwritable_log_never_breaks_the_call():
    """A log directory that cannot be created (its parent is a file, not a
    directory) must be swallowed by log_call -- the search result still
    prints and main() still returns 0."""
    def body(root):
        real_post = ec.post
        ec.post = fake_post({'results': [{'title': 't', 'url': 'u'}], 'costDollars': {'total': 0.004}}, {})
        blocker = os.path.join(root, 'tools', 'research')
        os.makedirs(os.path.dirname(blocker), exist_ok=True)
        open(blocker, 'w').close()   # a file where exa_cli expects a directory
        ec.LOG_DIR = os.path.join(blocker, 'runs')
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ec.main(['search', 'q'])
            check('exit code still 0', rc, 0)
            check('result still printed', json.loads(buf.getvalue())[0]['title'], 't')
        finally:
            ec.post = real_post
    with_root(body)


def test_main_never_prints_the_key():
    def body(root):
        real_post, real_key = ec.post, os.environ.get('EXA_API_KEY')
        ec.post = fake_post({'results': [], 'costDollars': None}, {})
        os.environ['EXA_API_KEY'] = 'sk-super-secret-value'
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                ec.main(['search', 'q'])
            check('key never printed', 'sk-super-secret-value' in buf.getvalue(), False)
        finally:
            ec.post = real_post
            if real_key is None:
                os.environ.pop('EXA_API_KEY', None)
            else:
                os.environ['EXA_API_KEY'] = real_key
        row = log_lines(root)[0]
        check('key never logged', 'sk-super-secret-value' in json.dumps(row), False)
    with_root(body)


TESTS = [test_search_logs_without_network, test_fetch_logs_urls_truncated, test_tags_included_only_when_set,
         test_no_tags_when_unset, test_unwritable_log_never_breaks_the_call, test_main_never_prints_the_key]


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} exa_cli tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
