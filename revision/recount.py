"""Independent arithmetic checks of each panel, using the published rows alone.

Run with ordinary Python 3.12. Uses no model, task files or network connection.
"""
import argparse
from collections import defaultdict
import csv
import hashlib
from itertools import product
import json
import math
from pathlib import Path
import re
from statistics import median, mean

import comparison
import cost_trial
import edge_checks

import price_range
import receipt_check
import reissue
import stamps
import thermal_receipts
from commissions import TASKS,commission


def check(ok,*why):
    if not ok:raise ValueError(why)


def almost(x,y):
    return math.isclose(float(x),float(y),rel_tol=1.e-10,abs_tol=1.e-10)


def rows(root,table):
    with (root/(table+'.csv')).open(encoding='utf-8-sig',newline='') as fp:
        return list(csv.DictReader(fp))


def index(rows,*axes):
    data={}
    for row in rows:
        key=tuple(row[k] for k in axes)
        check(key not in data,'duplicate',axes,key)
        data[key]=row
    return data


def product_check(lookup,*axes):
    check(set(lookup)==set(product(*axes)),'missing or extra case',axes)


def energy(folder):
    profiles=index(rows(folder,'reset_pairs'),'plant','levels')
    product_check(profiles,['1','2','3'],['8','16','32','64'])
    samples=traces=0
    speeds=[]
    for key,r in profiles.items():
        check(int(r['changed'])==int(r['changed_eligible'])==int(r['changed_screen'])==0 and
              int(r['same_selection_value'])==1 and int(r['valid_direct'])==int(r['valid_split'])
              and 0<=float(r['cost_error'])<.005,'different screens',key)
        if int(r['valid_direct']):
            check(abs(float(r['min_direct'])-float(r['min_split']))<.005,'different choices',key)
        else:
            check(not r['min_direct'] and not r['min_split'],'infeasible minimum',key)
        n=int(r['levels'])
        check((int(r['pairs']),int(r['profiles'])) in
               [(a*b,a+b) for a,b in product([n,n+1],repeat=2)],'grid dimensions',key)
        samples+=int(r['pairs'])
        traces+=int(r['profiles'])
        for m in ['split','direct']:
            stats=[float(r['seconds_'+m+'_'+str(i+1)]) for i in range(int(r['trials']))]
            check(len(stats)>=3 and min(stats)>0 and almost(median(stats),r['seconds_'+m]),'timing',key)
        speeds.append(float(r['seconds_direct'])/float(r['seconds_split']))
    grid=defaultdict(dict)
    for r in rows(folder,'reset_surface'):
        xy=float(r['offset_percent']),float(r['lower_percent'])
        field=grid[r['plant']]
        check(xy not in field and 0<=min(xy)<=max(xy)<=100,'surface point',xy)
        valid=int(r['valid'])
        check(valid in (0,1) and valid<=int(r['within_limits'])<=1 and
              valid==int(bool(r['excess_percent'])),'eligibility',xy)
        field[xy]=float(r['excess_percent']) if valid else None
    check(set(grid)=={i for (i,n),r in profiles.items() if n=='64' and int(r['valid_direct'])},'surface count')
    for plant,field in grid.items():
        x,y=map(set,zip(*field))
        product_check(field,x,y)
        r=profiles[plant,'64']
        used=[v for v in field.values() if v is not None]
        check(min(x)==min(y)==0 and max(x)==max(y)==100 and len(field)==int(r['pairs'])
              and len(used)==int(r['valid_direct']) and abs(min(used))<1.e-7,'inconsistent surface',plant)
    scan=index(rows(folder,'reset_schedule'),'plant','reserve')
    plants=['1','2','3']
    reserves=[str(i/2000) for i in range(9)]
    product_check(scan,plants,reserves)
    total=profiles_total=0
    for k in plants:
        start=scan[k,reserves[0]]
        size=int(start['pairs'])
        n=int(start['profiles'])
        d=n**2-4*size
        check(d>=0 and math.isqrt(d)**2==d and (n+math.isqrt(d))%2==0 and size>0,
              'nonrectangular scan',k)
        total+=size
        profiles_total+=n
        last=float(start['cost'])
        count=size
        for s in reserves:
            row=scan[k,s]
            cap=float(s)
            check(int(row['pairs'])==size and int(row['profiles'])==n and int(row['smaller_grids'])==4 and
                  0<=float(row['worst_difference'])<=.005,'unreconciled grids',k,s)
            check(0<int(row['eligible'])<=count and 0<=float(row['meter'])<=1.-cap+1.e-10 and
                  last<=float(row['cost'])+1.e-6 and abs(float(row['cost'])-float(row['replay']))<=.005 and
                  abs(float(row['replay'])-float(start['cost'])-float(row['increment']))<.005,
                  'inconsistent frontier',k,s)
            last=float(row['cost'])
            count=int(row['eligible'])
    return dict(pairs=samples,profiles=traces,median_ratio=round(median(speeds),3),
                bounded_pairs=total,bounded_profiles=profiles_total,recomputed_minima=len(scan))


def transfer(folder):
    counts=index(rows(folder,'transfer_sample'),'actor','controller','family','format')
    summary=index(rows(folder,'transfer_pairs'),'actor','format')
    influence=index(rows(folder,'transfer_influence'),'omitted')
    tags={tag:i for i,(_,tag,*_) in enumerate(TASKS)}
    actors='M'
    methods=['earlier','candidate']
    product_check(counts,actors,methods,tags,'01')
    product_check(summary,actors,['0','1','all'])
    product_check(influence,[*tags,'none'])
    check(len(tags)==8,'exercise families')
    for (_,_,fam,v),r in counts.items():
        data=commission(tags[fam],int(v)).reference
        cells=len(data)*(len(data[0])-1)
        flags=[int(r[k]) for k in ('present','readable','members','fields','ids','numbers','pass')]
        check(flags==sorted(flags,reverse=True) and set(flags)<={0,1} and
              int(r['summary']) in (0,1) and int(r['summary'])<=flags[4] and
              int(r['pass'])==min(int(r['summary']),flags[5]),'stage order',fam,v)
        check(int(r['cells'])==cells and 0<=int(r['matched_cells'])<=cells and
              flags[5]==int(int(r['matched_cells'])==cells),'number of cells',fam,v)
        check(0<=int(r['cached'])<=int(r['prompt']) and
              0<int(r['output'])+int(r['prompt'])<=int(r['tokens']) and
              0<int(r['calls'])<=int(r['turns']) and float(r['seconds'])>0,'usage',fam,v)
    deltas=[]
    results={}
    for (a,kind),r in sorted(summary.items()):
        group=[]
        for fam,v in product(tags,'01'):
            if kind not in ('all',v):continue
            u,w=[int(counts[a,method,fam,v]['pass']) for method in methods]
            group.append((u,w))
            if kind=='all':deltas.append((fam,w-u))
        before,after=map(sum,zip(*group))
        for key,z in [('before',before),('after',after),('n',len(group)),('gained',group.count((0,1))),
                      ('lost',group.count((1,0))),('both',group.count((1,1))),('neither',group.count((0,0)))]:
            check(z==int(r[key]),'paired outcomes',a,kind,key)
        check(almost((after-before)/len(group),r['change']),'delta')
        if kind=='all':results[a]=(before,after)
    for (omit,),r in influence.items():
        keep=[x for f,x in deltas if f!=omit]
        check(2*len(actors)*int(r['families'])==len(keep) and almost(mean(keep),r['mean_difference']),'influence',omit)
    return results


def costs(old,folder):
    limits,bands=cost_trial.LIMITS,cost_trial.BANDS
    spec,bank=cost_trial.cohort(old/'runs.csv',folder/'paired_dev.csv')
    actual=index(rows(folder,'cost_actors'),'actor','method')
    caps=index(rows(folder,'cost_caps'),'task','budget')
    trials=index(rows(folder,'cost_series'),'scope','budget')
    product_check(actual,'MQ',['general','candidate'])
    product_check(caps,limits,bands)
    product_check(trials,['five','standardized'],bands)
    def confirm(group,r):
        check(int(r['n'])==len(group),'cost group')
        for c in ('input_tokens','output_tokens','cached_input','agent_seconds','reported_tokens','uncached_input'):
            check(sum(int(x[c]) for x in group)==int(r[c]),'cost sum',c)
        for j in 'MQ':
            check(almost(mean(float(x[j]) for x in group),r['score_'+j]),'score mean',j)
    for (a,m),r in actual.items():confirm([bank[a,m,t] for t in spec],r)
    saved={t:bank['M','candidate',t] for t in spec}
    for i,b in enumerate(bands):
        fresh={}
        for t,(setting,slots) in limits.items():
            r=caps[t,b]
            check(r['setting']==setting and int(r['limit'])==slots[i] and 0<=float(r['score'])<=1,'cap',t,b)
            x={k:int(r[k]) for k in ('input_tokens','output_tokens','cached_input','agent_seconds',
                                      'reported_tokens','uncached_input')}
            check(min(x.values())>=0 and x['input_tokens']==x['uncached_input']+x['cached_input'] and
                  x['input_tokens']+x['output_tokens']==x['reported_tokens'],'cost partition',t,b)
            fresh[t]=dict(x,M=float(r['score']),Q=float(r['score']))
        if b=='default':check(fresh=={t:saved[t] for t in limits},'default repeated')
        confirm(list(fresh.values()),trials['five',b])
        confirm(list((saved|fresh).values()),trials['standardized',b])
    return dict(bands=len(bands),held_fixed=len(spec)-len(limits))


def handover(folder):
    runs=index(rows(folder,'paired_dev'),'task','actor')
    files=index(rows(folder,'output_files'),'task','actor')
    check(files.keys()==runs.keys() and len(runs)==58,'output census')
    matching=0
    for (t,a),x in files.items():
        y=files[t,'Q' if a=='M' else 'M']
        check(x['same_files']==y['same_files'] and x['same_files'] in ('0','1'),'comparison',t)
        if int(x['same_files']):
            check((x['size'],x['files'],x['screen'])==(y['size'],y['files'],y['screen']) and
                  int(x['files'])>0,'matching file sets',t)
            matching+=int(a=='M')
        check(min(int(x['files']),int(x['size']))>=0 and x['screen'],'invalid census',t)
    ratings=index(rows(folder,'general_archives'),'task','actor','method')
    screen=index(rows(folder,'archive_screen'),'task','actor','method')
    check(len(ratings)==18 and ratings.keys()==screen.keys(),'archive screen')
    readable=defaultdict(int)
    for (t,a,arm),r in screen.items():
        check(r['source'] in ('export','capture') and
              r['screen'] in ('no-file','multiple','parse','parts','content','open'),'archive status',t)
        check(min(int(r['files']),int(r['size']))>=0,'file count')
        if r['screen']=='open':
            check(int(r['files'])>0 and int(r['size'])>0,'empty archive')
        readable[a,arm]+=int(r['screen']=='open')
    return dict(compared=29,matches=matching,archive_readable=dict(readable))


def loads(folder):
    classes=['intact','one_node','opposed','orthogonal']
    fields=['resultant','work','nodal']
    r=index(rows(folder,'work'),'case','load')
    product_check(r,map(str,range(360)),classes)
    for i in range(360):
        group=[r[str(i),k] for k in classes]
        check(len({(v['elements'],v['dofs']) for v in group})==1,'different mesh',i)
        for x in group:
            check(int(x['cases'])==4 and int(x['dofs'])>0 and all(int(x[t]) in (0,1) for t in fields),
                  'load case',i)
            check(all(math.isfinite(float(x[t])) and float(x[t])>=0 for t in ('gap','betti')),'work',i)
    sample=index(rows(folder,'work_example'),'load','index')
    product_check(sample,classes,'0123456')
    base=[sample['intact',str(j)] for j in range(7)]
    field={(float(v['x_ft']),float(v['y_ft'])):float(v['u_ft']) for v in rows(folder,'field')}
    check(len(rows(folder,'field'))==len(field)==50 and all(map(math.isfinite,field.values())),'field')
    product_check(field,range(0,37,4),range(0,17,4))
    for v in base:
        check(abs(field[float(v['position_ft']),0]-float(v['u1_ft']))<1.e-12,'edge on cover')
    for k in classes:
        group=[sample[k,str(j)] for j in range(7)]
        for t in ('position_ft','u1_ft','u2_ft','u3_ft','u4_ft'):
            check([x[t] for x in group]==[x[t] for x in base],'changed support data',t)
        f=[float(x['delta_kip']) for x in group]
        check(almost(math.hypot(*f),0 if k=='intact' else 1),'norm',k)
        check(almost(abs(math.fsum(f)),1 if k=='one_node' else 0),'resultant',k)
        if k=='orthogonal':
            for n in range(1,5):
                u=[float(x['u'+str(n)+'_ft']) for x in group]
                check(abs(math.fsum(a*b for a,b in zip(u,f)))<=1.e-10*max(math.hypot(*u),1.),'orthogonality')
    return {k:[sum(int(r[str(i),k][s]) for i in range(360)) for s in fields] for k in classes}


def sections(folder):
    a=index(rows(folder,'application'),'stage','axis')
    product_check(a,['base','future','erection'],'XY')
    for (stage,axis),r in a.items():
        check(r['support']==('left' if stage=='erection' and axis=='Y' else 'simple'),'support state')
        check(0<=int(r['offset_units'])<=int(r['units']),'equipment counts')
        check(0<=float(r['centre_shift_cells'])<=float(r['largest_move_cells'])+1.e-9,'centre shift')
        dx=float(r['centre_shift_cells'])
        dy=float(r['stepped_deck_shift_cells'])
        check(dy>=0 and abs(dx-dy)-1.e-9<=float(r['combined_shift_cells'])<=dx+dy+1.e-9,
              'composition of first moments')
        check(0<=int(r['fringe_units'])<=int(r['units']) and 0<=float(r['reach_cells'])<=.500000001,
              'seat extension')
        for key in ('total_weight_error_kip','seat_error_ft','support_error_kip','station_moment_error_kip_ft',
                    'peak_shear_gap_kip','peak_moment_gap_kip_ft'):
            check(0<=float(r[key])<=1.e-6,'force reconciliation',key)
        for key in ('shear_shortfall_pct','moment_shortfall_pct'):
            check(0<=float(r[key])<=100,'peak shortfall',key)
    sample=rows(folder,'beam_example')
    check(len(sample)==101,'teaching stations')
    for j,r in enumerate(sample):
        x=j/10
        # Take moments on the shorter fragment. Compute the true moment
        # from the right, independently of the left-hand construction.
        check(almost(r['x_m'],x) and almost(r['snapped'],15*min(x,10-x)) and
              almost(r['distributed'],11*min(x,10-x)) and
              almost(r['continuous'],16*(10-x)-(10-x)**2-20*max(0.,3-x)),'teaching beam',j)
    physical=index(rows(folder,'inertia'),'case')
    lip=index(rows(folder,'lip'),'side','trial')
    product_check(lip,'WESN',map(str,range(36)))
    for (side,i),r in lip.items():
        check(r['extended']==r['void_refused']=='1' and float(r['deck_shift_cells'])>0,
              'invalid seat or test geometry',side,i)
        check(almost(r['reach_cells'],(int(i)+1)/80),'edge offset',side,i)
        for key in ('area_error_cells','centre_error_cells','polar_relative','translation_work','rotation_work'):
            check(0<=float(r[key])<=1.e-10,'edge integration',side,i,key)
    product_check(physical,map(str,range(240)))
    for (i,),r in physical.items():
        check(r['edge']==['simple','left','right'][int(i)%3] and
              int(r['points'])==1+int(i)%9 and float(r['grid_bias'])>=0,'layout',i)
        check(0<=float(r['transfer_error'])<1.e-8 and 0<=float(r['relative_error'])<1.e-8 and
              0<=float(r['station_error'])<1.e-7 and 0<=float(r['section_error'])<1.e-6,'quadrature',i)
        check({r['peak_away'],r['shear_away']}<={'0','1'},'flags',i)
    return {k:sum(int(r['peak_away']) for r in physical.values() if r['edge']==k)
            for k in ('simple','left','right')}


def factors(folder):
    data=index(rows(folder,'factors'),'case')
    product_check(data,map(str,range(480)))
    count=exact=unresolved=misses=wrong=0
    for (i,),r in data.items():
        n=int(r['drivers'])
        g=float(r['gamma'])
        check(n==int(i)%5+1 and 0<=g<=n and math.fmod(2*g,1)==0,'factor design')
        # k saturated drivers and, if needed, one fractional driver.
        k=int(g)
        vertices=math.comb(n,k)*2**k*(1 if k==g else 2*(n-k))
        check(int(r['combinations'])==vertices,'extreme cases')
        count+=vertices
        check(float(r['width'])>=0 and int(r['exact']) in (0,1) and
              (not int(r['exact']) or float(r['width'])==0),'boundedness')
        check(r['status'] in ('review','violation','within'),'decision')
        exact+=int(r['exact'])
        unresolved+=int(r['status']=='review')
        misses+=int(r['misses'])
        wrong+=int(r['wrong'])
    return dict(extremes=count,exact=exact,unresolved=unresolved,misses=misses,wrong=wrong)


def source_ids(files):
    """Derive both identities from the same manifest of mode and blob pairs.

    The kit hashes a flat file list. Git hashes recursive directory objects.
    A file must be present in both with the identical name, content and mode.
    """
    check(isinstance(files,dict) and bool(files),'harness inventory')
    kit=hashlib.sha256()
    root={}
    for path in sorted(files):
        desc=files[path]
        check(re.fullmatch(r'100(?:644|755) [0-9a-f]{40}',desc),'source member')
        kit.update(f'{desc} {path}\n'.encode())
        *parents,name=path.split('/')
        check(all(p not in ('','.','..') and '\0' not in p for p in [*parents,name]),'source path')
        d=root
        for part in parents:
            d=d.setdefault(part,{})
            check(isinstance(d,dict),'source prefix')
        check(name not in d,'duplicate path')
        d[name]=desc
    def tree(d):
        entries=[]
        for name,value in d.items():
            path=name.encode()
            if isinstance(value,dict):
                mode,oid,key=b'40000',tree(value),path+b'/'
            else:
                mode,hexcode=value.split()
                mode,oid,key=mode.encode(),bytes.fromhex(hexcode),path
            entries.append((key,mode+b' '+path+b'\0'+oid))
        raw=b''.join(line for k,line in sorted(entries))
        return hashlib.sha1(f'tree {len(raw)}\0'.encode()+raw,usedforsecurity=False).digest()
    return kit.hexdigest(),tree(root).hex()


def delivery(folder,tables):
    """Reconcile local Git blobs with the kit manifest and each handover digest."""
    data=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    actor=data['harness']
    issued={r['task']:r for r in rows(tables,'public_issue') if r['shared']=='1'}
    code=index(rows(tables,'trees'),'actor','condition')['M','default']
    check(actor['model_api']=='openai-compatible/ministral-8b' and not actor['dirty'],'model or dirty state')
    kit,git=source_ids(actor['files'])
    check(actor['tree']==kit and git==code['tree'] and actor['commit']==code['source'],'generation source')
    check(len(issued)==24 and set(data['tasks'])==set(issued)=={p.name for p in folder.iterdir() if p.is_dir()},
          'release task IDs')
    check(all(not f.is_symlink() and f.name!='trajectory.json' for f in folder.rglob('*')),'unsupported path')
    seen=set()
    sizes=0
    for k,item in data['tasks'].items():
        check(item['ended']=='ok' and item['tree']==actor['tree'],'measurement source',k)
        check(abs(float(item['reward'])-float(issued[k]['initial']))<1.e-6,'first grade',k)
        root=folder/k
        expected={'files/'+name:digest for name,digest in item['files'].items()}
        check(len(expected)==1 and bool(item['final_message']),'expected one delivery and receipt',k)
        name=next(iter(expected))
        expected['final_message.md']=item['final_message']
        actual={p.relative_to(root).as_posix():p for p in root.rglob('*') if p.is_file()}
        check(expected.keys()==actual.keys(),'release file list',k)
        for path,f in actual.items():
            buf=f.read_bytes()
            sizes+=len(buf)
            sha=hashlib.sha1(f'blob {len(buf)}\0'.encode('ascii')+buf,usedforsecurity=False).hexdigest()
            check(sha==expected[path],'blob identity',k)
        body=actual['final_message.md'].read_text(encoding='utf-8')
        refs=re.findall(r'(?<![a-f0-9])[a-f0-9]{64}(?![a-f0-9])',body.lower())
        digest=hashlib.sha256(actual[name].read_bytes()).hexdigest()
        check(actual[name].name in body and refs==[digest] and digest not in seen,'receipt',k)
        seen.add(digest)
    return dict(tasks=len(issued),receipts=len(seen),bytes=sizes)


def interfaces(earlier,root):
    """Keep procedure retention, byte identity and changes needing review distinct."""
    scenarios={'original','whitespace','revision','upper_suffix','mask'}
    arms={'narrow','office','general'}
    result={}
    previous=None
    for label,source in (('earlier',rows(earlier,'selector')),('current',rows(root,'calls_current'))):
        index(source,'intervention','original','selected','same_procedure','text_changed')
        counts=defaultdict(int)
        retained=defaultdict(int)
        for r in source:
            trial,arm,after=r['intervention'],r['original'],r['selected']
            same,changed,n=(int(r[x]) for x in ('same_procedure','text_changed','tasks'))
            check(trial in scenarios and arm in arms and after in arms and n>0,'route labels')
            check(same in (0,1) and changed in (0,1) and (not same or arm==after),'route assignment')
            check(changed or same,'unchanged brief routed differently')
            check(trial!='original' or not changed,'original mutated')
            counts[trial,arm,changed]+=n
            if changed:retained[trial]+=same*n
        for trial in scenarios:
            for arm,cases in [('narrow',16),('office',13),('general',0)]:
                check(sum(counts[trial,arm,c] for c in (0,1))==cases,'procedure count')
        if previous is not None:check(previous==counts,'selection experiment changed')
        previous=counts
        result[label]={name:(retained[name],sum(counts[name,a,1] for a in arms))
                       for name in sorted(scenarios-{'original'})}
    wires=rows(root,'bindings_current')
    index(wires,'intervention','expected_automatic','observed')
    counts=defaultdict(int)
    stats=defaultdict(int)
    controls={'new_folder','additional_package','additional_live_revision'}
    for r in wires:
        trial,act,n=r['intervention'],r['observed'],int(r['n'])
        check(n>0 and act in ('exact','link_review','binding_review','no_match','unexpected_accept','mismatch'),
              'file check')
        check(r['expected_automatic']==str(int(trial not in controls)),'unexpected class')
        counts[trial]+=n
        category='control' if trial in controls else ('original' if trial=='unmodified' else 'rename')
        stats[category,act]+=n
    check(counts==dict(unmodified=11,one_revision=54,extension_case=54,retired=54,
                       all_revised=11,new_folder=54,additional_package=11,additional_live_revision=54),
          'wire trials')
    result['bindings']={a+'_'+b:n for (a,b),n in sorted(stats.items())}
    return result


def main():
    home=Path(__file__).resolve().parent
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tables',type=Path,default=home/'tables')
    parser.add_argument('--earlier',type=Path,default=home/'earlier')
    parser.add_argument('--only',nargs='+',choices=['grades','costs','transfer','energy','loads','edits','files','sections','factors','interfaces','prices','checkpoints','reissue','receipts'])
    parser.add_argument('--report',type=Path)
    parser.add_argument('--artifacts',type=Path)
    opt=parser.parse_args()
    jobs={'grades':lambda:comparison.evaluate(opt.earlier,opt.tables,True,True),

          'receipts':lambda:(receipt_check.verify(opt.tables),thermal_receipts.summarize(opt.tables)),
          'prices':lambda:price_range.verify(opt.earlier,opt.tables),
          'reissue':lambda:reissue.verify(opt.tables/'reissue.csv',opt.earlier/'release.csv'),
          'checkpoints':lambda:edge_checks.summarize(opt.tables)[0]['upper']['chosen'],
          'interfaces':lambda:interfaces(opt.earlier,opt.tables),
          'factors':lambda:factors(opt.tables),
          'costs':lambda:costs(opt.earlier,opt.tables),'transfer':lambda:transfer(opt.tables),
          'energy':lambda:energy(opt.tables),'loads':lambda:loads(opt.tables),'sections':lambda:sections(opt.tables),
          'edits':lambda:stamps.summarize(opt.tables)[1],'files':lambda:handover(opt.tables)}
    for k in opt.only or jobs:
        result=jobs[k]()
        if k=='grades':
            if opt.report:check(result==opt.report.read_text(encoding='utf-8'),'report text differs from tables')
            result='complete'
        print(k,result)
    if opt.artifacts:print('release',delivery(opt.artifacts,opt.tables))


if __name__=='__main__':main()
