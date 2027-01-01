"""Independent check of a reported buoyancy length with uncertain last digits.

SI inputs. Compare fifth powers to keep both enclosure and overlap tests rational.
The uncertainty here is formatting only, with half a unit on either side.
"""
from dataclasses import dataclass
from fractions import Fraction
import re


def interval(lexeme):
    # Do not silently drop the last zero by converting to a float.
    if not isinstance(lexeme,str) or len(lexeme)>32 or not re.fullmatch(r'\d+(?:\.\d+)?',lexeme):
        raise ValueError('require a positive printed decimal')
    delta=Fraction(1,2*10**len(lexeme.partition('.')[2]))
    x=Fraction(lexeme)
    if x<=delta:raise ValueError('nonpositive lower bound')
    return x-delta,x+delta


@dataclass(frozen=True)
class Enclosure:
    left5:Fraction
    right5:Fraction
    printed:tuple

    def overlaps(self):
        lo,hi=self.printed
        return lo**5<=self.right5 and hi**5>=self.left5

    def decimal_bounds(self,places=4):
        """Round out, with integer root bracketing even at an exact power."""
        if not isinstance(places,int) or not 0<=places<=12:raise ValueError('bad precision')
        factor=10**places
        def below(x):
            goal=x*factor**5
            l,r=0,1
            while r**5<=goal:r*=2
            while r-l>1:
                k=(l+r)//2
                if k**5<=goal:l=k
                else:r=k
            return l
        l=below(self.left5)
        r=below(self.right5)
        r+=Fraction(r,factor)**5<self.right5
        return Fraction(l,factor),Fraction(r,factor)


def check_length(heat_mw,density,capacity,kelvin,gravity,diameter_m):
    q,r,c,t,g,d=map(interval,(heat_mw,density,capacity,kelvin,gravity,diameter_m))
    def fifth(k):
        j=1-k
        return (q[k]*10**6/(r[j]*c[j]*t[j]))**2/g[j]
    return Enclosure(fifth(0),fifth(1),d)


def compare_printed(ambient,summary):
    """Use one grid's applied power, not a pooled value from other cases."""
    def read(label,suffix,text=ambient):
        x=set(re.findall(label+r'\s*=\s*(\d+(?:\.\d+)?)\s*'+suffix,text))
        if len(x)!=1:raise ValueError('ambiguous printed input')
        return x.pop()
    heat=set(re.findall(r'front segment,\s*(\d+(?:\.\d+)?)\s*MW\b',summary))
    if len(heat)!=1:raise ValueError('ambiguous power')
    return check_length(heat.pop(),read(r'\brho_inf','kg'),read(r'\bcp','J'),read(r'\bT_inf','K'),
                        read(r'\bg','m/s'),read(r'Characteristic plume diameter D\*','m'))
