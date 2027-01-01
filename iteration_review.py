"""Checks on reported iteration histories and solver resource summaries."""
from dataclasses import dataclass
import math
import re


@dataclass(frozen=True)
class Relaxation:
    name:str
    step:int
    old:float
    new:float
    low:float
    high:float

    @property
    def multiples(self):
        return self.low/self.new,self.high/self.new


def loosened(text,start,end,ranges):
    """Compare reported envelopes against final tolerances without inferring a time series."""
    value=r'(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)'
    changes={}
    for var,old,new,step in re.findall(
            r'\b(Ux|p)\s+from\s+'+value+r'\s+to\s+'+value+r'\s+at\s+iter(?:ation)?\s+(\d+)\b',text,re.I):
        key=var.lower()
        if key not in ranges or int(step)>end:continue
        if key in changes:raise ValueError('ambiguous control change')
        old,new=float(old),float(new)
        a,b=ranges[key]
        if not (0<old<new and 0<a<=b and math.isfinite(b/new)):raise ValueError('bad control history')
        changes[key]=Relaxation(var,int(step),old,new,a,b)
    return list(changes.values()) if 0<=start<end else []


def effort(wall_seconds,usable,elapsed,case_count):
    """Time ratio before display rounding. Keep full-case increments observable."""
    if (any(not math.isfinite(x) or x<=0 for x in (wall_seconds,usable,elapsed,case_count))
            or int(case_count)!=case_count):
        raise ValueError('invalid timing record')
    per=wall_seconds*elapsed/usable
    return per,per*case_count


def profiles(readings):
    """Signed changes between successive reported grids, independent of spacing."""
    if len(readings)<3 or not all(math.isfinite(x) for x in readings):
        raise ValueError('incomplete sequence')
    changes=tuple(b-a for a,b in zip(readings,readings[1:]))
    return changes,any(x>0 for x in changes) and any(x<0 for x in changes)
