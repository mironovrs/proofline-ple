from collections import Counter
from decimal import Decimal
from types import SimpleNamespace
import unittest

from addenda import chronology, position_list, select
from estimate import Product, price, replay
from issue import bundle


class Revision(unittest.TestCase):
    def test_explicit_coordinates(self):
        points=[SimpleNamespace(x=6-i,y=i) for i in [3,0,2,1]]
        orders=position_list('FIRST, third AND fourth')
        for d,truth in (('south',[3,1,0]),('north',[0,2,3]),('west',[3,1,0]),('east',[0,2,3])):
            chosen,_=select(points,orders,'measured from the '+d)
            self.assertEqual([p.y for p in chosen],truth)
        self.assertEqual(position_list('1st through 3rd, and 5th'),(1,2,3,5))

    def test_unknowns(self):
        for text in ['first and first','4st','two','first plus another','last','fifth to first','11st']:
            with self.assertRaises(ValueError):
                position_list(text)
        row=SimpleNamespace(x=1,y=4)
        for msg,ranks in [('from west',(1,)),('from west',(3,)),('from south or from east',(1,2))]:
            with self.assertRaises(ValueError):
                select([row,row],ranks,msg)

    def test_issue_dates(self):
        make=lambda name,day:(name,'**Date of this addendum:** 2026-03-'+day)
        days=[make('ADD-3','15'),make('ADD-9','09'),make('ADD-1','26'),make('ADD-4','07')]
        self.assertEqual([name for _,name,_ in chronology(days,'2026-03-09')],['ADD-3','ADD-1'])
        for day in ['15','32']:
            with self.assertRaises(ValueError):
                chronology(days+[make('extra',day)],'2026-03-09')


def sample():
    products={'F':Product('F','Fitment','fixture',frozenset(),'ea',4,
                          ((1,Decimal('3.00')),(8,Decimal('1.50')),(12,Decimal('1.20'))))}
    parts=Counter({(('P','ext'),'F'):3,(('P','int'),'F'):5})
    bill,_,total=price(parts,products,10)
    takeoff=[dict(type_mark=m,description=m,quantity=n) for m,n in [('P',8),('R',0)]]
    loc={('X','P','B','int'):5,('Y','P','A','ext'):3}
    place=[dict(sheet=s,type_mark=m,grid_bay=g,condition=c,count=n) for (s,m,g,c),n in loc.items()]
    clauses=[dict(family='count',value=8,document='notice')]
    data=dict(loc=loc,stats={'drawn':6,'keyed':2},basket=parts,products=products,spare=10,
              total=total,marks={m:{'DESCRIPTION':m} for m in 'PR'},clauses=clauses,
              pairs={('P','ext'):3,('P','int'):5})
    files={'takeoff.csv':takeoff,'locations.csv':place,'bom.csv':bill,'register.csv':[dict(clauses[0])]}
    return data,files


class Audit(unittest.TestCase):
    def test_reorder(self):
        data,files=sample()
        for table in files.values():
            table.reverse()
        self.assertEqual(replay(bundle(files),data)['total'],'12.00')

    def test_changes_preserving_totals(self):
        for table,field,value in (
            ('bom','unit','box'),('bom','description','unsupported'),('locations','grid_bay','Q'),
            ('locations','sheet','L'),('locations','condition','ext'),('register','document','other'),
            ('takeoff','description','other')):
            data,files=sample()
            files[table+'.csv'][0][field]=value
            with self.subTest(table=table,field=field), self.assertRaises(ValueError):
                replay(bundle(files),data)

    def test_missing_and_surplus_lines(self):
        for kind in ('remove unused','duplicate','extra carton','split'):
            data,files=sample()
            if kind=='remove unused':
                files['takeoff.csv'].pop()
            elif kind=='duplicate':
                files['takeoff.csv'].append(dict(files['takeoff.csv'][0]))
            elif kind=='extra carton':
                files['bom.csv'][-1].update(quantity=16,extended_price='24.00')
            else:
                files['locations.csv'][0]['count']-=1
                files['locations.csv'].append(dict(files['locations.csv'][0],count=1))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                replay(bundle(files),data)
