"""Replay a small formula dialect from exported bytes, ignoring the cached results.

Only numerical references, ordinary arithmetic and rectangular SUMs are supported.
Reject everything else. No spreadsheet process or dynamic code execution.
"""
import math
import re
from openpyxl.utils.cell import get_column_letter,range_boundaries
from workings import value,finite
from recordset import workbook


_PATTERN=re.compile(r'(?<!\w)(?:(SUM)\()?(?:([A-Za-z_][A-Za-z_0-9]*)!)?([A-Z]{1,3}[1-9]\d{0,6})'
                    r'(?::([A-Z]{1,3}[1-9]\d{0,6}))?(?(1)\))',re.ASCII)


class Model:
    def __init__(self,data):
        book=workbook(data,formulas=True)
        self.cells={}
        self.formulas=[]
        try:
            for sheet in book:
                if (sheet.max_column or 0)*(sheet.max_row or 0)>150000:raise ValueError('oversized replay')
                for row in sheet.iter_rows():
                    for cell in row:
                        if cell.value is None:continue
                        key=(sheet.title,cell.coordinate)
                        self.cells[key]=cell.value
                        if cell.data_type=='f':self.formulas.append(key)
        finally:book.close()

    def recalculate(self,changes=None,roots=None):
        cache={k:finite(x) for k,x in (changes or {}).items() if k in self.cells}
        stack=set()
        def visit(key):
            if key in cache:return cache[key]
            if key in stack or len(stack)>80:raise ValueError('circular or deep formula')
            raw=self.cells[key]
            if not isinstance(raw,str) or not raw.startswith('='):return finite(raw)
            stack.add(key)
            symbols={}
            def sub(match):
                group,tab,a,b=match.groups()
                tab=tab or key[0]
                name='v'+str(len(symbols))
                if b:
                    if not group:raise ValueError('unaggregated block')
                    x,y,u,v=range_boundaries(a+':'+b)
                    if u<x or v<y or (1+u-x)*(1+v-y)>20000:raise ValueError('invalid range')
                    ans=math.fsum(visit((tab,get_column_letter(i)+str(j))) for i in range(x,u+1) for j in range(y,v+1))
                else:ans=visit((tab,a))
                symbols[name]=ans
                return name
            expr=_PATTERN.sub(sub,raw[1:].replace('$',''))
            ans=value(expr,symbols)
            stack.remove(key)
            cache[key]=ans
            return ans
        for key in roots or self.formulas:visit(key)
        return cache

    def audit(self,exported):
        values=self.recalculate()
        for tab,addr in self.formulas:
            col,row,_,_=range_boundaries(addr)
            observed=finite(exported[tab][row-1][col-1])
            if not math.isclose(observed,values[tab,addr],rel_tol=1.e-9,abs_tol=1.e-6):
                raise ValueError(f'exported formula mismatch at {tab}!{addr}')
        return values


def estimate_replay(data,tables):
    model=Model(data)
    original=model.audit(tables)
    # Shock the fringe rate and check every downstream project dollar using a new dependency pass.
    outcomes=[('Alternatives',f'T{i}') for i in range(2,len(tables['Alternatives'])+1)]
    costs=[('LaborRates',f'E{i}') for i in range(2,len(tables['LaborRates'])+1)]
    raised=model.recalculate({k:model.cells[k]+1 for k in costs},outcomes)
    flat=model.recalculate({('Markups','B6'):1.},outcomes)
    factor=float(tables['Markups'][5][1])
    for key in outcomes:
        row=tables['Alternatives'][int(key[1][1:])-1]
        if not math.isclose(flat[key]*factor,original[key],rel_tol=1.e-9):raise ValueError('escalation reference')
        # An extra dollar per labor hour must roll up once, at the same markups.
        delta=row[5]*row[19]/row[10]
        if not math.isclose(raised[key]-original[key],delta,abs_tol=1.e-5):raise ValueError('crew propagation')
    return len(model.formulas)
