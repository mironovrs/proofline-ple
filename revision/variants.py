"""Rebuild one local kit condition. Never edit the user's entry checkout.

Requires a full local clone of main and the table of measured Git trees.
All source and study commits must already be in the local repository.
"""
import argparse
import csv
from pathlib import Path
import re
import subprocess

from cost_trial import BANDS,LIMITS
from kit_delta import MODELS,NINE,prior

HOME=Path(__file__).resolve().parent
ANCHOR='a6907b16ae7940758b5f5a1a5f22bc5429cead09'
START='answer=await engineering.route(self) if use_library else None'
OFF='answer=None  # Study only. Keep the contract tools, bypass domain dispatch.'
SETTINGS=['PLAN_SAMPLES','SCHEDULE_SAMPLES','MEMBRANE_SAMPLES','DECK_SAMPLES','SEISMIC_SAMPLES']


def parameters(yaml,actor,condition):
    if actor not in MODELS or condition not in ('default','isolated','earlier',*BANDS):
        raise ValueError('unknown study variant')
    if actor=='Q' and condition not in ('default','isolated','earlier'):
        raise ValueError('numerical cap sweep used M')
    line='model_api: openai-compatible/ministral-8b'
    if (yaml.count(line)!=1 or 'PROOF_BUDGET: "500000"' not in yaml or '_SAMPLES:' in yaml
            or not yaml.endswith('\n') or '\r' in yaml):raise ValueError('unexpected generation YAML')
    yaml=yaml.replace(line,'model_api: openai-compatible/'+MODELS[actor])
    if condition not in ('default','isolated','earlier'):
        values={k:v[BANDS.index(condition)] for k,v in LIMITS.values()}
        if set(SETTINGS)!=set(values):raise ValueError('budget variables')
        yaml+=''.join('  '+k+': "'+str(values[k])+'"\n' for k in SETTINGS)
    return yaml


def edit(data):
    if data.count(START)!=1 or OFF in data:raise ValueError('unknown controller')
    return data.replace(START,OFF)


def git(where,*args):
    return subprocess.check_output(['git','-c','core.autocrlf=false','-C',str(where),*args])


def condition(table,who,label):
    with table.open(encoding='utf-8-sig',newline='') as f:
        selected=[r for r in csv.DictReader(f) if (r['actor'],r['condition'])==(who,label)]
    if len(selected)!=1:raise ValueError('one measured tree required')
    source,tree=(selected[0][k] for k in ['source','tree'])
    if any(not re.fullmatch('[a-f0-9]{40}',k) for k in [source,tree]):raise ValueError('Git identifiers')
    if (source==ANCHOR)!=(label=='earlier'):raise ValueError('inconsistent source')
    return source,tree


def materialize(main,out,actor,label,pins):
    commit,tree=condition(pins,actor,label)
    if git(main,'cat-file','-t',commit).strip()!=b'commit':raise ValueError('missing commit')
    if git(main,'ls-tree',commit,'artifacts'):raise ValueError('use a generation commit')
    yaml=git(main,'show',commit+':submission.yaml').decode()
    updated=parameters(yaml,actor,label)
    out.mkdir()
    git(out,'init','--quiet')
    git(out,'fetch','--quiet','--no-tags',str(main.resolve()),commit)
    git(out,'checkout','--detach','--quiet',commit)
    if label in ('earlier','isolated'):
        p=out/'harness.py'
        p.write_bytes(edit(p.read_bytes().decode()).encode())
    (out/'submission.yaml').write_bytes(updated.encode())
    git(out,'add','harness.py','submission.yaml')
    actual=git(out,'write-tree').decode().strip()
    if actual!=tree:raise ValueError('tree mismatch '+actual)
    # Attribute newly generated local variant commits to a generic study
    # identity. A tree can be identical even with different commit dates.
    if actual!=git(out,'rev-parse',commit+'^{tree}').decode().strip():
        git(out,'-c','user.name=Local reproduction','-c','user.email=local@example.invalid',
            'commit','--quiet','--no-gpg-sign','-m','Rebuild '+actor+' '+label)
    if git(out,'status','--porcelain'):raise ValueError('dirty checkout')
    print(actual)


def roster(path,group):
    spec,_=prior(path)
    def keep(k):
        kind,public=spec[k]
        return {'all':True,'judged':kind!='checks','public':public,
                'public-judged':public and kind!='checks','caps':k in LIMITS,'archives':k in NINE}[group]
    return ','.join(k for k in spec if keep(k))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    cmd=parser.add_subparsers(dest='command',required=True)
    ids=cmd.add_parser('ids')
    ids.add_argument('group',choices=['all','judged','public','public-judged','caps','archives'])
    ids.add_argument('--roster',type=Path,default=HOME/'earlier'/'runs.csv')
    make=cmd.add_parser('build')
    make.add_argument('main',type=Path)
    make.add_argument('destination',type=Path)
    make.add_argument('actor',choices=['M','Q'])
    make.add_argument('condition',choices=['isolated','earlier',*BANDS])
    make.add_argument('--pins',type=Path,default=HOME/'tables'/'trees.csv')
    opt=parser.parse_args()
    if opt.command=='ids':print(roster(opt.roster,opt.group))
    else:materialize(opt.main,opt.destination,opt.actor,opt.condition,opt.pins)
