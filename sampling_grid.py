"""Clock arithmetic for periodic studies, using exact decimal input values.

A simulation horizon and the span between stored fields are separate tests.
The latter assumes one output per regular physical time boundary, no restart
and no added snapshots at the ends. It does not impose an extra requirement.
"""
from dataclasses import dataclass
from math import ceil, floor, isqrt, sqrt
from fractions import Fraction
import re

from firstpass import rational


@dataclass(frozen=True)
class Study:
    period2:Fraction
    startup:Fraction
    cycles:int
    points:int
    interval:Fraction
    end:Fraction

    @property
    def period(self):
        return sqrt(self.period2)

    def verify(self):
        if self.interval<=0 or (self.interval*self.points)**2>self.period2:
            raise ValueError('write interval')
        if ((self.interval+Fraction(1,10000))*self.points)**2<=self.period2:
            raise ValueError('nonmaximal write interval')
        def valid(stop):
            return stop>=self.startup and (stop-self.startup)**2>=self.cycles**2*self.period2
        if not valid(self.end) or valid(self.end-Fraction(1,100)):
            raise ValueError('end time')

    def history(self,max_step):
        """Assume simulation and output clock both start at zero."""
        self.verify()
        step=rational(max_step)
        if step<=0:raise ValueError('time step ceiling')
        early=ceil(self.startup/self.interval)
        late=floor(self.end/self.interval)
        span=max(0,late-early)*self.interval
        tail=self.end-self.interval*late
        # Each regular write boundary partitions the allowed integration steps.
        whole=ceil(self.end/step)
        synchronized=late*ceil(self.interval/step)+ceil(tail/step)
        if synchronized<whole:raise ValueError('step accounting')
        length2=self.period2*self.cycles**2
        gaps=floor_sqrt(length2/self.interval**2)
        gaps+=int((gaps*self.interval)**2<length2)
        first_complete=(early+gaps)*self.interval
        return History(early,late,span,span**2>=length2,first_complete,whole,synchronized)


@dataclass(frozen=True)
class History:
    start_index:int
    end_index:int
    span:Fraction
    covers:bool
    first_complete:Fraction
    free_steps:int
    aligned_steps:int

    @property
    def count(self):
        return max(0,self.end_index-self.start_index+1)


def floor_sqrt(square):
    return isqrt(square.numerator//square.denominator)


def choose(width,coefficient,startup,cycles,points):
    """For f=c/sqrt(D), compare squared rational values on both reporting grids."""
    w,c,a,k,n=map(rational,(width,coefficient,startup,cycles,points))
    if min(w,c,k,n)<=0 or a<0 or int(k)!=k or int(n)!=n:
        raise ValueError('timing inputs')
    p2=w/c**2
    tick=floor_sqrt(10000**2*p2/n**2)
    if tick<1:raise ValueError('write grid too coarse')
    duration2=(100*k)**2*p2
    last=floor(100*a)+floor_sqrt(duration2)
    while last<100*a or (last-100*a)**2<duration2:last+=1
    plan=Study(p2,a,int(k),int(n),Fraction(tick,10000),Fraction(last,100))
    plan.verify()
    return plan


def read_block(text):
    """Only flat, scalar time controls. Never execute substitutions."""
    entries={}
    for line in text.splitlines():
        labels=line.partition('//')[0].strip()
        if not labels:continue
        row=re.fullmatch(r'([A-Za-z][A-Za-z0-9_]*)\s+([A-Za-z][\w.-]*|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*;',labels)
        if not row or row[1] in entries:raise ValueError('ambiguous control record')
        entries[row[1]]=row[2]
    return entries


def block(settings,plan):
    mandatory=('application','startFrom','startTime','stopAt','endTime','deltaT','adjustTimeStep',
               'maxCo','maxDeltaT','writeControl','writeInterval')
    if not all(key in settings for key in mandatory):
        raise ValueError('missing control')
    text='\n'.join(f'{key:<18}{settings[key]};' for key in mandatory)
    check=read_block(text)
    if check!={k:str(settings[k]) for k in mandatory}:raise ValueError('control readback')
    if (rational(check['startTime'])!=0 or check['startFrom']!='startTime' or check['stopAt']!='endTime'
        or rational(check['endTime'])!=plan.end or rational(check['writeInterval'])!=plan.interval
        or check['writeControl']!='adjustableRunTime' or check['adjustTimeStep']!='yes'
        or not 0<rational(check['deltaT'])<=rational(check['maxDeltaT']) or rational(check['maxCo'])<=0):
        raise ValueError('time-control conflict')
    plan.verify()
    return text
