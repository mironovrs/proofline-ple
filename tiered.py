"""Choose one listed product per assembly requirement at pooled price tiers."""
from collections import Counter,defaultdict
from decimal import Decimal
from itertools import product
import math


def cents(v):
    value=Decimal(v)*100
    if not value.is_finite() or value<0 or int(value)!=value:raise ValueError('cent precision required')
    return int(value)


def total(rows,products,codes):
    net=Counter()
    for (_,quantity,menu),code in zip(rows,codes,strict=True):
        if code not in menu:raise ValueError('ineligible item')
        net[code]+=quantity
    return sum(cents(products[code].price(q))*q for code,q in net.items())


def choose(rows,products):
    """Overlapping menus, each unsplittable. Price only installed demand."""
    menus=[menu for _,_,menu in rows]
    if math.prod(len(menu) for menu in menus)<=4000:
        return min(product(*menus),key=lambda cs:(total(rows,products,cs),len(set(cs)),cs))
    return order(rows,products)


def order(rows,products):
    """Binary assignment and one active interval per product with positive sales.

    Each tier quantity is linked to its own lower and upper break points, and
    their sum must equal the aggregate net requirement for that catalogue line.
    All units get the same rate. Audit the nominal optimum in integer cents.
    """
    import numpy as np
    from scipy.optimize import Bounds,LinearConstraint,milp
    from scipy.sparse import coo_matrix
    variables=[]
    coefficients=[]
    low=[]
    high=[]
    def column(cost=0,limit=1):
        variables.append((cost,limit))
        return len(variables)-1
    def add(terms,a,b):
        for j,q in terms:coefficients.append((len(low),j,q))
        low.append(a)
        high.append(b)
    inventory=defaultdict(list)
    allocations=[]
    for _,q,menu in rows:
        possible={code:column() for code in menu}
        for code,i in possible.items():inventory[code].append((i,-q))
        allocations.append(possible)
        add(((i,1) for i in possible.values()),1,1)
    for code,demand in inventory.items():
        limit=-sum(v for _,v in demand)
        switches=[]
        tiers=products[code].tiers
        for t,(start,unit) in enumerate(tiers):
            if start>limit:break
            end=min(limit,tiers[t+1][0]-1) if t+1<len(tiers) else limit
            active=column()
            volume=column(cents(unit),end)
            add([(volume,1),(active,-start)],0,limit)
            add([(volume,1),(active,-end)],-limit,0)
            switches.append((active,1))
            demand.append((volume,1))
        add(switches,0,1)
        add(demand,0,0)
    if len(variables)>18000 or len(coefficients)>180000:raise ValueError('large substitution study')
    cost,upper=zip(*variables)
    if any(v>100_000_000 for v in upper) or sum(a*b for a,b in variables)>=2**50:
        raise ValueError('oversized currency model')
    i,j,v=zip(*coefficients)
    mat=coo_matrix((v,(i,j)),shape=(len(low),len(variables))).tocsc()
    ans=milp(cost,integrality=np.ones(len(cost)),bounds=Bounds(0,upper),
             constraints=LinearConstraint(mat,low,high),
             options={'mip_rel_gap':0.,'time_limit':10.})
    if not ans.success or ans.x is None:raise ValueError('open substitution problem')
    solution=np.rint(ans.x)
    activity=mat@solution
    if (np.max(abs(ans.x-solution))>1.e-6 or (solution<0).any() or (solution>upper).any() or
        (activity<low).any() or (activity>high).any()):raise ValueError('invalid integer purchase')
    codes=[next(code for code,i in menu.items() if solution[i]) for menu in allocations]
    if abs(total(rows,products,codes)-ans.fun)>.001:raise ValueError('procurement mismatch')
    return codes


def assign(needs,products):
    """Solve each connected component of eligible substitutes independently."""
    rows=[]
    linked=defaultdict(set)
    checked=set()
    for pair,count,choices in needs:
        menu=tuple(sorted(set(choices)))
        if not menu or type(count) is not int or count<=0:raise ValueError('invalid demand')
        if len({products[k].unit for k in menu})!=1:raise ValueError('inconsistent units of purchase')
        for k in menu:
            if k not in checked:
                # The equal-menu shortcut requires monotonic all-units discounts.
                book=products[k].tiers
                if not book or book[0][0]!=1:raise ValueError('missing base rate')
                last,unit=0,None
                for start,rate in book:
                    c=cents(rate)
                    if type(start) is not int or start<=last or (unit is not None and c>unit):
                        raise ValueError('invalid quantity discount')
                    last,unit=start,c
                checked.add(k)
            linked[k].add(len(rows))
        rows.append((pair,count,menu))
    basket=Counter()
    todo=set(range(len(rows)))
    while todo:
        todo_stack=[min(todo)]
        component=[]
        while todo_stack:
            i=todo_stack.pop()
            if i not in todo:continue
            todo.remove(i)
            component.append(rows[i])
            for code in rows[i][2]:
                todo_stack.extend(sorted(linked.pop(code,())))
        menu=component[0][2]
        if all(r[2]==menu for r in component):
            # For every part j and q_j <= Q, r_j(q_j) >= r_j(Q).
            # Pooling on the best eligible part at Q attains the lower bound.
            n=sum(q for _,q,_ in component)
            best=min(menu,key=lambda code:(products[code].price(n),code))
            selection=[best]*len(component)
        else:
            selection=choose(component,products)
        for (pair,n,_),code in zip(component,selection,strict=True):basket[pair,code]+=n
    return basket
