"""Compare explicitly listed alternatives under source-backed equations.

Each row must be an independent whole alternative. Shared-stock constraints,
coupled interactions and count limits require a portfolio model instead.
"""
import math
import balance
import enclosure


def split(plan):
    if set(plan)-{'confirm','incumbent'}!={'mode','objective','checks'}:raise ValueError('unexpected offers fields')
    obj=plan['objective']
    if (set(obj)-{'file','member','sheet','rows','by','column','unit'} or
        len(obj['by'])!=1 or obj['column'] in obj['by']):raise ValueError('use a single distinct option key')
    balance.scale([obj['unit']])
    checks=plan['checks']
    if not isinstance(checks,dict) or not 1<=len(checks)<=5:raise ValueError('give one to five limits')
    if 'confirm' in plan:
        from residual import agree
        other=plan['confirm']
        if not isinstance(other,dict) or set(other)!=set(checks):raise ValueError('missing confirmation')
        for key in checks:
            if not agree(checks[key],other[key]):raise ValueError('review the two interpretations of '+key)
    files=[obj['file']]
    plans={}
    for label,c in checks.items():
        if not (isinstance(label,str) and 1<=len(label)<=40):raise ValueError('use short limit names')
        if set(c)!={'columns','left','right','tolerance','sense','unit'}:raise ValueError('incomplete limit')
        table={k:v for k,v in obj.items() if k not in ('unit','column')}
        table['columns']=c['columns']
        if obj['column'] in {v[0] for v in table['columns'].values()}:
            raise ValueError('keep the decision objective separate')
        q=dict(mode='equation',inputs=[table],**{k:v for k,v in c.items() if k!='columns'})
        enclosure.define(q)
        plans[label]=q
    return obj,plans,files


def rank(plan,files,details=False):
    obj,checks,_=split(plan)
    prices={}
    for r in balance.table(obj,files):
        k=r[obj['by'][0]]
        v=balance.number(r[obj['column']])
        if (type(k) not in (str,int) or not str(k).strip() or len(str(k))>90 or
            str(k).startswith('=') or str(k) in prices or len(prices)>=300):
            raise ValueError('need one to 300 distinct short options')
        prices[str(k)]=v
    if not prices:raise ValueError('empty order')
    result={}
    for name,q in checks.items():
        rows={}
        enclosure.compare(q,files,rows)
        if set(rows)!={(k,) for k in prices}:raise ValueError('inconsistent option keys')
        result[name]=rows
    classes={s:[] for s in ('certified','unresolved','violated')}
    rows={}
    for k in sorted(prices,key=lambda j:(prices[j],j)):
        status='certified'
        marks={}
        for name,measurements in result.items():
            state,margin=measurements[k,]
            if state=='violated' or (state=='unresolved' and status=='certified'):status=state
            marks[name]=dict(state=state,margin=margin,unit=checks[name]['unit'])
        classes[status].append(k)
        rows[k]=dict(state=status,value=float(prices[k]),checks=marks)
    if 'incumbent' in plan:
        k=plan['incumbent']
        if k not in classes['certified']:raise ValueError('the known feasible order no longer passes')
    selected=next(iter(classes['certified']),None)
    waiting=next(iter(classes['unresolved']),None)
    possible=[k for k in (selected,waiting) if k is not None]
    lower=min((prices[k] for k in possible),default=None)
    gap=prices[selected]-lower if selected else None
    if gap is not None and not math.isfinite(float(gap)):raise ValueError('invalid objective')
    focus={k:rows[k] for k in (selected,waiting) if k is not None}
    return dict(screen='offers',minimize=obj['column'],unit=obj['unit'],selected=selected,
                counts={s:len(ids) for s,ids in classes.items()},
                lower_bound=float(lower) if lower is not None else None,
                remaining_gap=float(gap) if gap is not None else None,
                held_if_cheaper=[k for k in classes['unresolved'] if not selected or prices[k]<prices[selected]][:4],
                candidates=rows if details else focus,
                confirmed='confirm' in plan,incumbent=plan.get('incumbent'),
                scope='Independent listed options and stated limits only. Recheck source units and final order.')


HELP=('For standalone bids use mode "offers". It minimizes one objective over rows certified under every '
      'listed equation, flagging cheaper unresolved rows. Example '
      '{"mode":"offers","objective":{"file":"bids.csv","by":["id"],"column":"price","unit":"USD"},'
      '"checks":{"duty":{"columns":{"v":["rating","A",0.5],"n":["sets","1"],"d":["demand","A"]},'
      '"left":"n*v","right":"d","sense":">=","unit":"A","tolerance":0}}}. '
      'All readings in each row describe one complete option. Check up to five equations. '
      'Optionally supply incumbent (a documented feasible id) or confirm (a check dictionary from an independent '
      'interpretation, keyed like checks). Disagreement on source fields, radii, direction or normalized polynomial '
      'margin stops the comparison. Agreement can still encode a shared error. '
      'For a second reading using a separate model context pass read_again in place of confirm. '
      'Map each check name to {"quote":"exact condition from the project request"} or add "excerpt":"E1" '
      'to quote a fingerprinted source excerpt. Use one complete condition per check, three checks at most. '
      'Inside a quote object add "orientation":"headings" only for an unconditional inclusive comparison '
      'whose two sides each use a distinct column name. It takes direction from the clause and matches '
      'headings to the independent expressions. Inspect raw and aligned signs and confirm the wording. '
      'The reader gets headings, units and the quoted condition. Verify their authority and scope. '
      'Screening does not certify the final order. Rerun a separate equation check on saved results.')
