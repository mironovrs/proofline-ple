"""Materialize a fresh source-only run checkout and verify its Git tree before use.

Run on Linux from the full companion checkout with main in its history.
The destination must not exist. This script never runs a task or contacts a model.
A tree ID covers file modes and exact contents independent of a commit message.
"""
from pathlib import Path
import subprocess
import argparse

HOME=Path(__file__).resolve().parent
REPO=HOME.parent
BASE='6ea1db23c1578bd9e5e04ed54796fde10e06dc67'
DRAFT='1a8bb5ee3e07d811544dde884653860e483573e3'
READER='33e8eab29939a5f2a48afd283e2c5e5480697ebd'
EXPORT='a6907b16ae7940758b5f5a1a5f22bc5429cead09'
TREE={
 ('M','general'):'ed51828167cc579f514f88c9d178590486ce7626',
 ('Q','general'):'ee6dfcf67ec47a714566afadb74e7f8024e1b4dd',
 ('M','full'):'b6e3d4db78a91cff33312181f6ec4bdd68aba84c',
 ('Q','full'):'f6bbea103f98e3e06c046e450d1bacd9831a5530',
 ('M','tools'):'a99796a22e8962980d2ba0784240d11d6557d7eb',
 ('Q','tools'):'2c9051b50243310042cb3104e4b42de6232300fa',
 ('M','small'):'d9638a8509c4b32b6d268c179382c9d5a38237e7',
 ('M','medium'):'fb5f9986a320adb6d37bfa85b39814d28536f7aa',
 ('M','bridge'):'d065eaeefb770cfd5374243d4fe442ba8416a08c',
 ('M','stress'):'b5f5a67a3d26e9cf1c8671de06e44a7988b16d47',
 ('M','draft'):'11322f8ff2cc69794656237a2e656c2e1511a6e1',
 ('M','reader'):'05c7c55f510ec414ab75455011b587b7d90b0e4a',
 ('M','release'):'17db0f79faf6a33b93b3bfb09ed90d8cdced89f0',
 ('M','site16'):'822a6078bf8443aa909680cb07204a78af3c95e6',
 ('M','site8'):'644d0578b354c41587f489661d3f2259f5ee52cd',
 ('M','site24'):'2722d5b9b719f97b14586d4b7f193b9797e70ab1',
 ('M','site64'):'061d26d55f1cf0f558ec08bb1d19e3fd32f65779',
 ('M','site12'):'9da9278c909b68b25eb062b7bb2220017f5b94d5',
 ('M','site28'):'c4485de47140cc061287fd756810518124919d70',
 ('M','site20'):'054a8e743de36cc376c779b443983dce81728363',
}
LEVELS={'small':(4,2,30,3,90),'medium':(32,64,105,45,120),
        'bridge':(256,256,190,90,180),'stress':(12000,4096,1000,720,600)}
LIMITS=['PLAN','SCHEDULE','MEMBRANE','DECK','SEISMIC']


def make(actor,arm,dst):
    dst=dst.resolve()
    if dst.exists() or REPO==dst or REPO in dst.parents:
        raise ValueError('supply a fresh path outside the source tree')
    if (actor,arm) not in TREE:raise ValueError('this combination was not part of the study')
    def git(*args):
        return subprocess.check_output(['git','-C',str(dst),*args]).decode().strip()
    dst.mkdir(parents=False)
    git('init','-q')
    source={'release':EXPORT,'draft':DRAFT,'reader':READER}.get(arm,BASE)
    git('fetch','-q','--no-tags',str(REPO),source)
    git('checkout','-q','--detach',source)
    assert not (dst/'artifacts').exists()
    if arm=='general':
        git('apply','--index','--whitespace=nowarn',str(HOME/'general.patch'))
    if arm=='tools':
        h=dst/'harness.py'
        old=h.read_text(encoding='utf-8')
        route='answer=await engineering.route(self) if use_library else None'
        assert old.count(route)==1
        new=old.replace(route,'answer=None  # Study only. Keep the contract tools, bypass domain dispatch.')
        h.write_text(new,encoding='utf-8',newline='\n')
    spec=dst/'submission.yaml'
    text=spec.read_text(encoding='utf-8')
    assert text.count('openai-compatible/ministral-8b')==1
    if actor=='Q':text=text.replace('openai-compatible/ministral-8b','openai-compatible/qwen35-9b')
    if arm=='general':text+='  PROOF_LIBRARY: "off"\n'
    if arm.startswith('site'):
        text+=f'  PLAN_SAMPLES: "{int(arm[4:])}"\n'
    if arm in LEVELS:
        order=(0,4,2,1,3) if arm in ('small','medium') else range(5)
        for i in order:text+=f'  {LIMITS[i]}_SAMPLES: "{LEVELS[arm][i]}"\n'
    spec.write_text(text,encoding='utf-8',newline='\n')
    git('add','--','submission.yaml','harness.py')
    actual=git('write-tree')
    if actual!=TREE[actor,arm]:raise RuntimeError('source tree differs from study, got '+actual)
    if git('status','--porcelain'):
        git('-c','user.name=Local study','-c','user.email=local@example.invalid',
            'commit','-qm',f'Local {actor} {arm} study')
    assert git('rev-parse','HEAD^{tree}')==actual and not git('status','--porcelain')
    print(actor,arm,actual)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('actor',choices=['M','Q'])
    ap.add_argument('arm',choices=sorted({a for m,a in TREE}))
    ap.add_argument('destination',type=Path)
    opt=ap.parse_args()
    make(opt.actor,opt.arm,opt.destination)
