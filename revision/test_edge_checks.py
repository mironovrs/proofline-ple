"""Analytical controls for the measurements in Figure J."""
from itertools import combinations
from math import hypot, sqrt
from unittest import TestCase

import edge_checks as ec


class Edge(TestCase):
    def setUp(self):
        # Four individual readings constrain A through D. The remaining
        # three components can move in any way preserving their sum.
        self.u = [[float(i == j) for j in range(7)] for i in range(4)]

    def test_exact_plane(self):
        rank, p = ec.project(self.u)
        self.assertEqual(rank, 5)
        signal = ec.gains(p)
        self.assertEqual(len(signal), 21)
        for k, v in signal.items():
            reference = 1 / sqrt(3) if not set(k) & set('ABCD') else 0
            self.assertAlmostEqual(v, reference, places=7)

    def test_redundant_case(self):
        rank, p = ec.project(self.u[:3] + [self.u[0]])
        self.assertEqual(rank, 4)
        scores = ec.gains(p, ec.THREE)
        self.assertEqual(len(scores), 35)
        self.assertAlmostEqual(max(scores.values()), .5)
        self.assertAlmostEqual(scores['AEG'], 0, places=7)

    def test_volume_and_worst_case(self):
        rows = [[(i-3)**k for i in range(7)] for k in range(1,5)]
        rank, p = ec.project(rows)
        self.assertEqual(rank, 5)
        minors = [p[i][i]*p[j][j]-p[i][j]**2 for i,j in combinations(range(7), 2)]
        self.assertAlmostEqual(sum(minors), 1)
        self.assertGreaterEqual(max(ec.gains(p).values()), 1/sqrt(21))
        for i,r in enumerate(p):
            self.assertAlmostEqual(sum(r), 0)
            for u in rows:
                self.assertAlmostEqual(ec.dot(r,u), 0)
            self.assertAlmostEqual(hypot(*r)**2, p[i][i])

    def test_scale_and_reordering(self):
        a = [[(j+1)**i for j in range(7)] for i in range(1,5)]
        b = [[t*s for t in r] for s,r in zip((1e10,-2,4,1e-8),reversed(a))]
        rank, p = ec.project(a)
        r2, p2 = ec.project(b)
        self.assertEqual(rank, r2)
        for k,v in ec.gains(p).items():
            self.assertAlmostEqual(v, ec.gains(p2)[k], places=9)

    def test_rounded_to_zero(self):
        r, _ = ec.project([[0]*7 for _ in range(4)])
        self.assertEqual(r, 1)
        self.assertRaises(ValueError, ec.keyed, [])

    def test_known_eigenvalues(self):
        self.assertAlmostEqual(ec.small_two(1.,-.3,1.), .7)
        self.assertAlmostEqual(ec.small_three(1.,0.,0.,1.,0.,1.), 1.)
        self.assertAlmostEqual(ec.small_three(.9,.2,0.,.9,0.,.8), .7)
        self.assertAlmostEqual(ec.small_three(1.,-.2,-.2,1.,-.2,1.), .6)
