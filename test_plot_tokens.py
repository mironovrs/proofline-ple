import unittest
from plot_tokens import Run,read,transform
from pageviews import Frame


class Tokens(unittest.TestCase):
    def setUp(self):
        self.frame=Frame(100,30,400,200)
        self.tokens=[Run('4A',103,24,7),Run('PLAN',130,24,7),Run('SCALE: NTS',130,15,4),
                     Run('XY',149,156,6),Run('R-305',143,143,5),Run('SECT',179,151,4)]

    def test_scattered(self):
        a,b,c,d,e,f=self.tokens
        for items in (self.tokens,self.tokens[::-1],[a,d,e,b,f,c]):
            block=read(items,[self.frame])['4A']
            self.assertEqual(block.title,'PLAN')
            self.assertEqual(block.refs,[('R-305','XY','SECT')])

    def test_ambiguity(self):
        extra=[Run('1',150,157,6),Run('2',107,24,7),self.tokens[4],Run('PLAN',185,149,4)]
        for p in extra:
            with self.assertRaises(ValueError):read(self.tokens+[p],[self.frame])
        for j in range(6):
            with self.assertRaises(ValueError):read(self.tokens[:j]+self.tokens[j+1:],[self.frame])

    def test_sheet_title_outside_a_view(self):
        extra=[Run('SITE OVERALL',490,50,5),Run('PLAN',490,43,5)]
        block=read(self.tokens+extra,[self.frame])['4A']
        self.assertEqual(block.refs,[('R-305','XY','SECT')])
        for orphan in (Run('PLAN',310,46,5),Run('SECT',402,151,4)):
            with self.assertRaises(ValueError):
                read(self.tokens+[Run('R-308',375,143,5),orphan],[self.frame])

    def test_matrices(self):
        self.assertEqual(transform('5',[0,2,-2,0,60,55],[0,-1,1,0,9,10],4),Run('5',40,73,8))
        with self.assertRaises(ValueError):
            transform('DETA',[0,2,-2,0,60,55],[1,0,0,1,9,10],4)
        with self.assertRaises(ValueError):Run('1',0,float('nan'),5)
        with self.assertRaises(ValueError):read(self.tokens,[Frame(100,30,157,200)])
