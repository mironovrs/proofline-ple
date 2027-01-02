"""Sensitivity to unknown ordered linear prices. No provider prices are assumed.

Write the three prices per cached, fresh and output token as c <= i <= o.
Total charge is c*all + (i-c)*(fresh+output) + (o-i)*output.
At a common price schedule within an actor, the aggregate cost ratio must
lie between the three ratios of cumulative counts. Every endpoint is sharp.
The same result can be obtained by evaluating three normalized price triples.
"""
import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
from pathlib import Path


@dataclass(frozen=True)
class Run:
    prompt:int
    cached:int
    output:int
    grade:tuple

    def vertices(self):
        if (not 0<=self.cached<=self.prompt or self.output<0 or not self.grade
            or not all(0<=v<=1 for v in self.grade)):raise ValueError('invalid run')
        n=self.output+self.prompt
        return n,n-self.cached,self.output


def measure(pairs):
    """Use a common judge within task and a common price list within cohort."""
    if not pairs:raise ValueError('empty cohort')
    base=[0,0,0]
    new=[0,0,0]
    lower=upper=F()
    for before,after in pairs:
        for i,(l,r) in enumerate(zip(before.vertices(),after.vertices(),strict=True)):
            base[i]+=l
            new[i]+=r
        changes=[r-l for l,r in zip(before.grade,after.grade,strict=True)]
        lower+=min(changes)
        upper+=max(changes)
    if min(base)<=0:raise ValueError('base cohort has a zero charge at an endpoint')
    ratios=tuple(F(m,n) for n,m in zip(base,new))
    return (*ratios,min(ratios),max(ratios),lower/len(pairs),upper/len(pairs))


def summarize(actor,scope,units):
    all_pairs=[p for seq in units.values() for p in seq]
    if len(units)<2 or any(not v for v in units.values()):raise ValueError('insufficient matched units')
    a,b,c,l,r,x,y=measure(all_pairs)
    omitted=[measure([p for name,seq in units.items() if k!=name for p in seq]) for k in units]
    def fmt(z):return f'{float(z):.8f}'
    return dict(actor=actor,scope=scope,tasks=len(all_pairs),units=len(units),
                all_tokens=fmt(a),fresh_and_output=fmt(b),output_only=fmt(c),
                ratio_low=fmt(l),ratio_high=fmt(r),score_low=fmt(x),score_high=fmt(y),
                drop_ratio_low=fmt(min(t[3] for t in omitted)),drop_ratio_high=fmt(max(t[4] for t in omitted)),
                drop_score_low=fmt(min(t[5] for t in omitted)),drop_score_high=fmt(max(t[6] for t in omitted)))


def read(path):
    with path.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))


def indexed(rows,keys):
    result={tuple(r[k] for k in keys.split()):r for r in rows}
    if len(result)!=len(rows):raise ValueError('duplicate observation')
    return result


def kit(row,*judges,prefix=''):
    p,c,o,total=(int(row[prefix+k]) for k in ('input_tokens','cached_input','output_tokens','reported_tokens'))
    if p+o!=total:raise ValueError('token sum mismatch')
    return Run(p,c,o,tuple(F(row[x]) for x in judges))


def build(earlier,tables):
    out=[]
    past=indexed(read(earlier/'runs.csv'),'task actor method')
    day=indexed(read(tables/'paired_dev.csv'),'task actor')
    off=indexed(read(tables/'general_archives.csv'),'task actor method')
    fresh=indexed(read(tables/'transfer_sample.csv'),'family format actor controller')
    if tuple(map(len,(past,day,off,fresh)))!=(116,58,18,32):raise ValueError('size mismatch')
    for actor in ('M','Q'):
        dev={k:kit(r,'current_M','current_Q') for (k,a),r in day.items() if a==actor}
        if len(dev)!=29:raise ValueError('missing task')
        for label in ('general','full'):
            cases={}
            for task,candidate in dev.items():
                source=kit(past[task,actor,label],'grade_M','grade_Q')
                if label=='full':
                    aligned=kit(day[task,actor],'earlier_M','earlier_Q',prefix='earlier_')
                    if source!=aligned:raise ValueError('prior pairing mismatch')
                cases[task]=[(source,candidate)]
            out.append(summarize(actor,'development_vs_'+label,cases))
        if actor!='M':continue
        keys={k for k,a,m in off if a==actor}
        if len(keys)!=9 or not keys<=dev.keys():raise ValueError('unmatched archive')
        cases={k:[tuple(kit(off[k,actor,m],'score') for m in ('earlier','candidate'))] for k in sorted(keys)}
        out.append(summarize(actor,'dispatch_off',cases))
        families={k for k,v,a,m in fresh if a==actor}
        if len(families)!=8:raise ValueError('unmatched commission')
        cases=defaultdict(list)
        for k in sorted(families):
            for form in ('0','1'):
                def trial(label):
                    r=fresh[k,form,actor,label]
                    return Run(*(int(r[c]) for c in ('prompt','cached','output')),(F(r['pass']),))
                cases[k].append((trial('earlier'),trial('candidate')))
        out.append(summarize(actor,'new_commissions',cases))
    return out


def verify(earlier,tables):
    rows=build(earlier,tables)
    if read(tables/'price_range.csv')!=[{k:str(v) for k,v in r.items()} for r in rows]:
        raise ValueError('price endpoints changed')
    return len(rows)


def main():
    here=Path(__file__).parent
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--earlier',type=Path,default=here/'earlier')
    parser.add_argument('--tables',type=Path,default=here/'tables')
    parser.add_argument('--write',action='store_true')
    a=parser.parse_args()
    if a.write:
        data=build(a.earlier,a.tables)
        with (a.tables/'price_range.csv').open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=data[0].keys(),lineterminator='\n')
            w.writeheader()
            w.writerows(data)
    print(verify(a.earlier,a.tables),'verified cohorts')


if __name__=='__main__':main()
