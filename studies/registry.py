"""Reconstruct the cable-module factorial BEFORE a fresh official run.

Use a checkout with the published historical commit. This tool creates a new
local study directory without any saved deliverables. It never writes to the
original repository or to a run. Keep the historical controller fixed because
the current calculation and drawing code also changed.
"""
from pathlib import Path
import argparse
import hashlib
import subprocess


REVISION='97a8b48b834a41d20297e945f8a525e678eaaca3'


def git(root, *args, data=None):
    return subprocess.run(['git', '-C', str(root), *args], input=data, check=True,
                          stdout=subprocess.PIPE).stdout


def register(t):
    if t.count('def register(') != 1 or t.count('def narrative(') != 1:
        raise ValueError('unexpected module')
    return t[t.index('def register('):t.index('def narrative(')]


def name(t):
    line, = [l for l in t.splitlines() if l.strip().startswith('def name(pat):')]
    return line


def variant(original, extended, wide, exact):
    narrow, broad = register(original), register(extended)
    method = broad if wide else narrow
    method = method.replace(name(method), name(broad if exact else narrow))
    result = original.replace(narrow, method)
    compile(result, '<register study>', 'exec')
    return result


def make(dst, wide, exact):
    src = Path(__file__).resolve().parents[1]
    if dst == src or src in dst.parents or dst.exists():
        raise ValueError('supply a new path outside the submission')
    try:
        commit=git(src,'rev-parse','--verify',REVISION+'^{commit}').decode().strip()
    except subprocess.CalledProcessError as e:
        raise ValueError('use a full local clone with the historical commit '+REVISION) from e
    if commit!=REVISION:raise ValueError('incorrect historical source')
    print('Historical control',commit)
    dst.mkdir(parents=True)
    # Copy only tracked source, including the recipe. No dev exports or git history.
    for raw in git(src, 'ls-tree', '-r', '-z', '--name-only', commit).split(b'\0'):
        if not raw or raw.split(b'/')[0] in (b'artifacts', b'runs'):
            continue
        rel = raw.decode('utf-8')
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(git(src, 'show', commit+':'+rel))
    git(dst, 'init', '-q')
    module = dst / 'cable_issue.py'
    extended = module.read_text('utf-8')
    git(dst, 'apply', '--whitespace=nowarn', 'studies/template.patch')
    original = module.read_text('utf-8')
    module.write_text(variant(original, extended, wide, exact), encoding='utf-8', newline='\n')
    for file in [dst / 'cables.py', module]:
        print(file.name, hashlib.sha256(file.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--wide', action='store_true', help='include the extended requirement set')
    parser.add_argument('--exact', action='store_true', help='preserve exact file names')
    cfg = parser.parse_args()
    make(cfg.destination.resolve(), cfg.wide, cfg.exact)
