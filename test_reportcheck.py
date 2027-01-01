from unittest import TestCase
from reportcheck import Register,quantity


class Report(TestCase):
    def setUp(self):
        self.r=Register('Daytime minimum 1.56 MW. Absolute minimum 820 kW. Headroom +400 kW. '
                        'Test duration 90 min. Rated drop -5 V. Ambient 0 °C. Difference 1 Δ°C.')

    def test_scale_and_sign(self):
        for v in ['1,560 kW','1.5 hours','−5 V','32 °F','273.15 K','1.8 Δ°F','Headroom 0.4 MW']:
            known,held=self.r.compare(v)
            self.assertTrue(known and not held,v)
        for v in ['1.56 kW','90 s','-5 kV','+5 V','90 MW','1.8 °F','1.56 MWh',
                  'Absolute minimum 1.56 MW','820 kW solar window minimum']:
            self.assertTrue(self.r.compare(v)[1],v)

    def test_declared_roles(self):
        reg=Register('Measured 100 A. Model 200 A.',bindings=[('rating',100,'A')])
        self.assertTrue(reg.compare('Nameplate 0.2 kA')[1])
        self.assertFalse(reg.compare('Requested capacity 0.1 kA')[1])
        self.assertTrue(reg.replacement('100 A','0.1 kA'))
        self.assertFalse(reg.replacement('100 A','100 A. 200 mA'))
        self.assertFalse(reg.replacement('100 A. 200 A','100 A'))
        self.assertFalse(reg.replacement('100 A','200 A'))
        self.assertEqual(quantity('2','ft/min'),quantity('.01016','m/s'))
