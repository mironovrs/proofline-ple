import unittest

from iteration_review import effort,loosened,profiles


class Iterations(unittest.TestCase):
    def test_loose(self):
        txt='Ux from 0.00001 to 3e-4 at iter 200, p from 1e-6 to 4e-6 at iteration 410'
        history={'ux':(0.0006,0.0012),'p':(5e-6,9e-6)}
        changes=loosened(txt,110,400,history)
        self.assertEqual(len(changes),1)
        self.assertEqual(changes[0].multiples,(2.,4.))
        with self.assertRaises(ValueError):loosened(txt+' '+txt,100,450,history)
        with self.assertRaises(ValueError):loosened(txt.replace('3e-4','1e-7'),100,450,history)

    def test_cases(self):
        self.assertEqual(effort(75,12,4,6),(25,150))
        for bad in (0,-1,float('nan'),.5):
            with self.assertRaises(ValueError):effort(80,10,6,bad)
        self.assertAlmostEqual(effort(1000,3,7,9)[1],21000.)

    def test_peaks(self):
        self.assertEqual(profiles([3,5,4]),((2,-1),True))
        self.assertEqual(profiles([3,5,5]),((2,0),False))
        self.assertTrue(profiles([1,4,4,3])[1])
        with self.assertRaises(ValueError):profiles([1,4])
        with self.assertRaises(ValueError):profiles([2,4,float('nan')])
