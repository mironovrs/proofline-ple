"""Produce a separate uncommitted study tree. Do not run this inside the submitted code tree."""
from pathlib import Path
import argparse
import subprocess


def variant(parent,dst):
    if dst.exists() or parent in dst.parents:raise ValueError('supply a fresh path outside the source tree')
    def git(*args):
        return subprocess.check_output(['git','-C',str(parent),*args])
    names=git('ls-tree','-r','--name-only','-z','HEAD').decode().split('\0')
    if any(v.startswith('artifacts/') for v in names):
        raise ValueError('use the clean study source without artifacts')
    if git('rev-parse','HEAD^{tree}').decode().strip()!='b6e3d4db78a91cff33312181f6ec4bdd68aba84c':
        raise ValueError('expected study tree, see paper README')
    subprocess.run(['git','clone','-q','--no-local',str(parent),str(dst)],check=True)
    file=dst/'harness.py'
    command='answer=await engineering.route(self) if use_library else None'
    body=file.read_bytes().decode('utf-8')
    assert body.count(command)==1
    edited=body.replace(command,'answer=None  # Study only. Keep the contract tools, bypass domain dispatch.')
    compile(edited,'harness.py','exec')
    file.write_bytes(edited.encode('utf-8'))


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('source',type=Path)
    ap.add_argument('destination',type=Path)
    opts=ap.parse_args()
    variant(opts.source.resolve(),opts.destination.resolve())
