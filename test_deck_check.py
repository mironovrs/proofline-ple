from unittest import TestCase
from types import SimpleNamespace as N
import deck_check as d


class ZoneReplay(TestCase):
    def setUp(self):
        spec=N(strength=20,pressure=60,shear=200,weight=1,flex=.02,bearing=100)
        self.p=N(dx=5,module=4,livecases=[[[4,2,27],[3,5,4]],[[6,7,30],[3,5,7]]],
                 dead=2,roof=1,deflection=120,choices=[spec],vacuum=[[6,7,9],[7,10,7]],
                 drifts={('P','N'):(16,4,8,4)},requested_drifts=[('P','N')])
        self.labels={0:'A'}
        self.layout=[[0,0,-1],[0,0,0]]
        self.cases=[dict(q=[[20,30,1400],[71,51,60]],case='S05'),
                    dict(q=[[20,30,1400],[111,51,60]],case='S06')]
        self.doc=d.report(self.p,self.layout,self.cases,self.labels)
        self.book={'DesignBasis':[['key','amount'],['load',1]],
                   'Drifts':[['name','face','peak','start','end'],['P','N',16,8,4]],
                   'CalcSummary':[['name'],['A','S06',111,200,10,20,8.2,60]]}

    def review(self):
        return d.verify(self.p,self.book,self.layout,self.cases,self.labels,{'load':1},self.doc)

    def test_cells(self):
        self.assertEqual(self.review(),5)
        self.assertIn('shear | S06 | 0, 4',self.doc)
        self.assertIn('gravity | S02 | 5, 0',self.doc)

    def test_edited(self):
        for k,r,i,v in [('CalcSummary',1,1,'S05'),('CalcSummary',1,6,8.3),('Drifts',1,3,7),
                        ('DesignBasis',1,1,1.1),('DesignBasis',1,1,True)]:
            row=self.book[k][r]
            before=row[i]
            row[i]=v
            self.assertRaises(ValueError,self.review)
            row[i]=before

    def test_moved_peak(self):
        self.cases[1]['q'][1]=[51,111,60]
        self.assertRaisesRegex(ValueError,'stale critical cell',self.review)

    def test_rectangle_sorting(self):
        self.p.choices*=2
        self.layout[0][0]=1
        a=d.report(self.p,self.layout,self.cases,{0:'A',1:'B'})
        b=d.report(self.p,self.layout,self.cases,{1:'B',0:'A'})
        self.assertEqual(a,b)
        self.assertNotEqual(a,d.report(self.p,self.layout,self.cases,{1:'A',0:'B'}))

    def test_omitted(self):
        self.book['Drifts'].pop()
        self.assertRaisesRegex(ValueError,'drift keys',self.review)
