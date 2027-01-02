from fractions import Fraction as F
import io
import csv
import json
import random
import unittest
import zipfile

from commissions_check import assess,expected
from receipt_check import extract,radius,feasible,roster


class Receipts(unittest.TestCase):
    def test_numeric_rows(self):
        from receipt_check import separate,join
        trial=dict(actor='M',controller='earlier',family='pump',format='0',status='ready',
                   values='{"006":{"quantity":"1.050"}}')
        blank=dict(trial,format='1',status='table',values='')
        brief,cells=separate([trial,blank])
        self.assertEqual(join(brief,cells),[trial,blank])
        self.assertRaises(ValueError,join,brief,cells*2)

    def test_hot_stream_alone(self):
        from thermal_receipts import CP,sources,evaluate,loss_pattern
        for variant in ('0','1'):
            job=roster()['mix',variant]
            true={r['equipment_id']:r for r in job.reference}
            control=evaluate(job,true)
            self.assertFalse(any(c[2] for pair in control.values() for c in pair))
            without_loss={}
            for k,row in sources(job).items():
                hot,cold=F(row['hot_L_s']),F(row['cold_L_s'])
                th,tc=F(row['hot_C']),F(row['cold_C'])
                out=(th*hot+tc*cold)/(hot+cold)
                without_loss[k]=dict(mixed_C=str(float(out)),cooling_kW=str(float(CP*hot*(th-out))))
            answer=evaluate(job,without_loss)
            self.assertTrue(all(not hot[2] and cold[2] for hot,cold in answer.values()))
            self.assertEqual(loss_pattern(job,answer),7)
            self.assertEqual(loss_pattern(job,control),0)

    def test_shared_column(self):
        both=[F(1),F(7)]
        self.assertEqual(radius(both,both,0,F(0),True),F(14,3))
        self.assertEqual(radius(both,both,0,F(18),True),F(16,3))
        self.assertEqual(radius(both,both,0,F(18),False),F(10,3))
        self.assertEqual(radius(both,both,0,F(8),True),3)

    def test_one_common_precision(self):
        values=[F(3)]*7
        self.assertEqual(radius(values,values,0,F('21.008'),True),F(1,1000))
        self.assertTrue(feasible(values,values,2,F('21.008'),True,F(1,1000)))
        self.assertFalse(feasible(values,values,2,F('20.991'),False,F(1,1000)))

    def test_enumerated_integer_intervals(self):
        from itertools import product
        rng=random.Random(67)
        for shared in (True,False):
            for _ in range(110):
                x=[rng.randrange(-5,6) for i in range(3)]
                y=x if shared else [rng.randrange(-5,6) for i in range(3)]
                w=rng.randrange(3)
                total=rng.randrange(-12,13)
                eps=rng.randrange(4)
                def grid(seq):return product(*(range(v-eps,v+eps+1) for v in seq))
                def rank(t):return t[w]==max(t)
                def adequate(t):return abs(sum(t)-total)<=eps
                if shared:brute=any(rank(t) and adequate(t) for t in grid(x))
                else:brute=any(rank(t) for t in grid(y)) and any(adequate(t) for t in grid(x))
                f=[F(i) for i in x]
                g=[F(i) for i in y]
                self.assertEqual(brute,feasible(f,g,w,F(total),shared,F(eps)))
                r=radius(f,g,w,F(total),shared)
                self.assertEqual(brute,r<=eps)
                self.assertTrue(feasible(f,g,w,F(total),shared,r))
                if r:self.assertFalse(feasible(f,g,w,F(total),shared,r-F(1,10000)))

    def test_lost_input_and_impossible_total(self):
        for job in roster().values():
            def emit(rows,receipt):
                data=io.StringIO()
                writer=csv.DictWriter(data,fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
                package=io.BytesIO()
                with zipfile.ZipFile(package,'w') as z:
                    z.writestr(job.detail,data.getvalue())
                    z.writestr(job.receipt,json.dumps(receipt))
                blob=package.getvalue()
                verdict=assess(job,blob)
                return verdict['pass'],extract(job,verdict,blob)['consistent']
            ref=expected(job)
            self.assertEqual(emit(job.reference,ref),(1,'1'))
            bad=dict(ref,total=ref['total']+7)
            self.assertEqual(emit(job.reference,bad),(0,'0'))
            rows=[{**r,job.total:r[job.total]+1} for r in job.reference]
            self.assertEqual(emit(rows,bad),(0,'1'))
            self.assertEqual(emit(rows,dict(bad,governing='absent')),(0,''))


if __name__=='__main__':unittest.main()
