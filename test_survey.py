"""Synthetic metrology tests. No benchmark inputs are used."""
import unittest
from types import SimpleNamespace
import numpy as np
from scipy.spatial.transform import Rotation
import survey


class SurveyTest(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(591)
        self.control = np.array([[1.1, 6, 2.8], [28., 4.7, 7.], [31., 27., 6.1], [3., 25., 4.]])

    def cloud(self, centers, radius):
        unit = self.rng.normal(size=(len(centers), 135, 3))
        unit /= np.linalg.norm(unit, axis=2, keepdims=True)
        tags = centers[:, None, :] + radius*unit + self.rng.normal(0, .0005, unit.shape)
        return self.rng.permutation(tags.reshape(-1, 3))

    def test_bent_axes_and_shuffled_points(self):
        for i in range(20):
            r = Rotation.random(random_state=self.rng).as_matrix()
            t = self.rng.normal(0, 170, 3)
            x = self.control @ r + t
            fit = survey.register(self.cloud(x, .18), self.control, .18)
            self.assertAlmostEqual(np.linalg.det(fit.r), 1)
            self.assertLess(fit.withheld, .002)
            np.testing.assert_allclose(x @ fit.r+fit.t, self.control, atol=.001)

    def test_equal_assignments_and_inconsistent_control(self):
        square = np.array([[0, 0, 0], [0, 10, 0], [10, 10, 0], [10, 0, 0]], dtype=float)
        with self.assertRaises(ValueError):
            survey.register(self.cloud(square, .15), square, .15)
        with self.assertRaises(ValueError):
            survey.register(self.cloud(self.control, .15), self.control*1.04, .15)
        with self.assertRaises(ValueError):
            survey.register(self.cloud(self.control[:3], .15), self.control, .15)

    def test_opening_reconciliation(self):
        x, z = np.mgrid[.01:35:.22, .02:22:.19].reshape(2, -1)
        keep = ~(((x > 6) & (x < 12.5) & (z < 12))
                 | ((x > 21) & (x < 29) & (z > 7) & (z < 17)))
        v = np.c_[x[keep], np.zeros(keep.sum()), z[keep]]
        v += self.rng.normal(0, .009, v.shape)
        p = SimpleNamespace(top=22, width=35, depth=40, logs={
            'door': SimpleNamespace(key='door', wall='S', a=6, b=12.5, height=12, raised=False),
            'vent': SimpleNamespace(key='vent', wall='S', a=21, b=29, height=10, raised=True)})
        found, extra = survey.compare(v, p)
        self.assertEqual(set(found), set(p.logs))
        self.assertFalse(extra)
        p.logs['door'].b -= 1.0
        found, extra = survey.compare(v, p)
        self.assertEqual(set(found), {'vent'})
        self.assertEqual(len(extra), 1)

    def test_bad_vertex_layout(self):
        with self.assertRaises(ValueError):
            survey.ply(b'ply\nformat ascii 1.0\nelement vertex 11\nend_header\n')
