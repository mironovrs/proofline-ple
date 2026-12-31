"""Independent small integer check with direct assignment and per-period counting."""
from shifts31 import Block, Use, window
from random import Random
from itertools import product
import unittest


def exact(blocks,caps,starts,radius):
    finish=max(starts[b.key]+b.duration for b in blocks)
    release=max([finish]+[starts[b.key]+u.stop for b in blocks for u in b.uses])
    options=[range(max(0,starts[b.key]-radius),starts[b.key]+radius+1) for b in blocks]
    best=None
    for select in product(*options):
        where=dict(enumerate(select))
        ends=[s+b.duration for s,b in zip(select,blocks)]
        if best is not None and sum(ends)>=best:continue
        if max(ends)>finish:continue
        if any(ends[i]>s for s,b in zip(select,blocks) for i in b.after):continue
        draws={k:[0]*release for k in caps}
        ok=True
        for b in blocks:
            for u in b.uses:
                s=where[b.key]
                if s+u.stop>release:
                    ok=False
                    break
                for d in range(s+u.first,s+u.stop):
                    draws[u.resource][d]+=u.amount
                    if draws[u.resource][d]>caps[u.resource]:
                        ok=False
                        break
                if not ok:break
            if not ok:break
        if ok:best=sum(ends)
    return best


class Tests(unittest.TestCase):
    def test_exact(self):
        for seed in range(4312,4412):
            rng=Random(seed)
            starts={}
            blocks=[]
            caps={'plant':4,'stock':9}
            at=0
            for i in range(rng.randint(3,5)):
                n=rng.randint(2,5)
                tail=n+rng.randint(0,3)
                uses=[Use('plant',0,1,rng.randint(1,4)),Use('plant',n-1,n,rng.randint(1,4)),
                      Use('stock',0,n,rng.randint(3,8)),Use('stock',n,tail,rng.randint(1,3))]
                parents={j for j in range(i) if rng.random()<.26}
                blocks.append(Block(i,n,parents,uses))
                starts[i]=at
                at+=tail
            rad=rng.randint(1,2)
            result=window(blocks,caps,starts,rad)[1]
            self.assertEqual(result['status'],0)
            self.assertEqual(result['new'],exact(blocks,caps,starts,rad),msg=str(seed))

    def test_gap(self):
        from shifts31 import jobs
        from schedule import priority_decoder
        from itertools import permutations
        blocks=jobs([4,17,27],5)
        ids,decode,_,_=priority_decoder(blocks,{'crane':1},15)
        orders=[decode(dict(zip(ids,p))) for p in permutations(range(3))]
        self.assertEqual(min(it[0][1] for it in orders),20)
        start,result=window(blocks,{'crane':1},orders[0][1],3)
        self.assertEqual(result['new'],19)


if __name__=='__main__':unittest.main()
