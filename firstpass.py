"""First attainment of a level in a sampled, piecewise-linear signal.

The time grid is fixed. Each ordinate lies in its own closed box. No trend
or distribution is assumed. The possible first-hit times can be disconnected
even when every member of that box crosses. Keep the gaps and censoring.
"""
from dataclasses import dataclass
from fractions import Fraction


def rational(x):
    if isinstance(x,Fraction):return x
    if isinstance(x,bool) or len(str(x))>40:raise ValueError('bad reading')
    from decimal import Decimal
    try:y=Decimal(str(x))
    except Exception as e:raise ValueError('bad reading') from e
    if not y.is_finite() or abs(y.as_tuple().exponent)>60:raise ValueError('bad reading')
    return Fraction(y)


@dataclass(frozen=True)
class Window:
    lo:Fraction
    hi:Fraction
    open_start:bool=False

    def contains(self,t):
        return self.lo<=t<=self.hi and (t>self.lo or not self.open_start)


@dataclass(frozen=True)
class Reach:
    windows:tuple
    starts_above:bool
    may_miss:bool

    @property
    def certain(self):
        return bool(self.windows) and not (self.starts_above or self.may_miss)

    def range_if_certain(self):
        if not self.certain:raise ValueError('unresolved first passage')
        return self.windows[0].lo,self.windows[-1].hi

    def all_in(self,lo,hi):
        return self.certain and self.windows[0].lo>=lo and self.windows[-1].hi<=hi

    def intersects(self,lo,hi):
        return any(v.hi>=lo and (v.lo<hi or (v.lo==hi and not v.open_start)) for v in self.windows)


def first(time,low,high,level):
    if not (2<=len(time)<=40000 and len(time)==len(low)==len(high)):
        raise ValueError('incompatible reading counts')
    t,x,y=(list(map(rational,seq)) for seq in [time,low,high])
    z=rational(level)
    if any(a>b for a,b in zip(x,y)) or any(a>=b for a,b in zip(t,t[1:])):
        raise ValueError('bad clock or bounds')
    above=y[0]>z
    windows=[]
    def record(a,b,exclude=False):
        if a>b or (exclude and a==b):raise ValueError('empty crossing')
        if windows and windows[-1].hi==a:
            prev=windows.pop()
            windows.append(Window(prev.lo,b,prev.open_start))
        else:windows.append(Window(a,b,exclude))
    if x[0]<=z<=y[0]:record(t[0],t[0])
    for i in range(len(t)-1):
        if x[i]>=z:break
        if y[i+1]<z:continue
        # First passage at this segment requires the left endpoint below
        # the threshold. Passage time decreases in either endpoint value.
        a,b=t[i:i+2]
        if y[i+1]==z:
            record(b,b)
            continue
        left=min(y[i],z)
        right=max(x[i+1],z)
        earliest=a+(b-a)*(z-left)/(y[i+1]-left)
        latest=a+(b-a)*(z-x[i])/(right-x[i])
        record(earliest,latest,left==z)
    return Reach(tuple(windows),above,max(x)<z)


def envelope(time,signal,level,radius):
    q=rational(radius)
    if q<0:raise ValueError('negative uncertainty')
    values=list(map(rational,signal))
    return first(time,[v-q for v in values],[v+q for v in values],level)


def margin(time,signal,level,deadline):
    """Minimum uniform increase of samples to hit the level by an inclusive deadline.

    A negative value is the height already exceeded. On an incomplete
    interval, only the ordinate interpolated at the cut can join the knots.
    """
    if len(time)!=len(signal) or len(time)<2:raise ValueError('bad trace')
    t,s=list(map(rational,time)),list(map(rational,signal))
    z,d=map(rational,(level,deadline))
    if not t[0]<=d<=t[-1] or any(a>=b for a,b in zip(t,t[1:])):
        raise ValueError('bad deadline')
    top=s[0]
    for i,(a,b) in enumerate(zip(t,t[1:])):
        if d>=b:top=max(top,s[i+1])
        else:
            top=max(top,s[i]+(s[i+1]-s[i])*(d-a)/(b-a))
            break
    return z-top


def whole(q):
    """Nearest unit, half up for elapsed times."""
    if q<0:raise ValueError('negative elapsed time')
    return int(rational(q)+Fraction(1,2))
