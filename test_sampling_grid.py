import dataclasses
from fractions import Fraction
import unittest
from sampling_grid import choose,block,read_block


class Clocks(unittest.TestCase):
    def test_exact_and_irrational_events(self):
        a=choose('2.25','1.25','0.001',4,24)
        self.assertEqual(a.interval,Fraction(1,20))
        self.assertEqual(a.end,Fraction(481,100))
        b=choose('2.249999999999999999','1.25','0.00',4,24)
        self.assertEqual(b.interval,Fraction(499,10000))
        self.assertEqual(b.end,Fraction(48,10))
        c=choose('2.250000000000000001','1.25','0.00',4,24)
        self.assertEqual(c.end,Fraction(481,100))
        for kw in [dict(end=a.end+Fraction(1,100)),dict(interval=a.interval+Fraction(1,10000))]:
            self.assertRaises(ValueError,dataclasses.replace(a,**kw).verify)
        for args in [(0,1,1,20,20),(1,1,-1,20,20),(1,1,1,20,0),(1,2000,1,20,50),(2,1,2.4,1.3,1)]:
            self.assertRaises(ValueError,choose,*args)

    def test_record_span_is_distinct(self):
        a=choose(1,1,.01,2,10)
        h=a.history(.04)
        self.assertEqual((h.start_index,h.end_index,h.count),(1,20,20))
        self.assertFalse(h.covers)
        self.assertEqual(h.first_complete,Fraction(21,10))
        self.assertEqual((h.free_steps,h.aligned_steps),(51,61))
        b=choose(1,1,.1,2,10).history(.04)
        self.assertTrue(b.covers)
        self.assertEqual(b.span,2)
        self.assertEqual(b.count,21)

    def test_dictionary(self):
        a=choose(1,1,.1,2,10)
        args=dict(application='mockSolver',startFrom='startTime',startTime='0',stopAt='endTime',
                  endTime='2.10',deltaT='0.002',adjustTimeStep='yes',maxCo='0.8',maxDeltaT='0.1',
                  writeControl='adjustableRunTime',writeInterval='0.1000')
        text=block(args,a)
        self.assertEqual(read_block(text),args)
        for key,bad in [('application','demo; other yes'),('writeInterval','.11'),('startFrom','latestTime'),
                        ('endTime','2.099'),('deltaT','0.2'),('writeControl','timeStep')]:
            self.assertRaises(ValueError,block,{**args,key:bad},a)
        self.assertRaises(ValueError,read_block,text+'\nmaxCo 0.1;')
