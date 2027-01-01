from unittest import TestCase
import plan_audit as audit


class Plan(TestCase):
    def test_bill(self):
        items=[('Level',12,5,'1,450 N'),('Level',29,5,'1,850 N')]
        self.assertEqual(audit.labels(items,items[::-1]),2)
        for actual in [[items[0],items[0]],items[:1],
                       [('Level',12.1,5,items[0][3]),items[1]],
                       [('Plan',12,5,items[0][3]),items[1]],
                       [('Level',12,5,'1,450 kN'),items[1]],
                       [('Level',29,5,items[0][3]),('Level',12,5,items[1][3])]]:
            with self.assertRaises(ValueError):audit.labels(items,actual)

    def test_extents(self):
        run=[('X',(0,0),(7,3)),('Y',(0,0),(7,3))]
        audit.equal_lines(run,[('X',(7,3),(0,0)),run[1]])
        for actual in [[run[0],run[0]],[run[0],('Y',(0,0),(3,7))],run+run]:
            with self.assertRaises(ValueError):audit.equal_lines(run,actual)


    def test_force(self):
        for axis in (0,1):
            for x in (-7.1,1.3,-.03,.005,0.,.0049):
                point=(8,-2)
                lines=audit.arrow(point,axis,x,7.1)
                audit.read_arrow([l[::-1] for l in lines[::-1]],axis,point,x)
                self.assertRaises(ValueError,audit.read_arrow,lines[1:],axis,point,x)
                if abs(x)>=.005:
                    self.assertRaises(ValueError,audit.read_arrow,lines,axis,point,-x)
                    self.assertRaises(ValueError,audit.read_arrow,lines,1-axis,point,x)
                    self.assertRaises(ValueError,audit.read_arrow,lines,axis,(8.1,-2),x)
                    self.assertRaises(ValueError,audit.read_arrow,lines[:-1]+[((7,7),(9,9))],axis,point,x)

    def test_footprint(self):
        ring=[(1,1),(3,1),(3,8),(1,8)]
        key=audit.ring_key(ring)
        self.assertEqual(key,audit.ring_key((ring[2:]+ring[:2])[::-1]))
        self.assertNotEqual(key,audit.ring_key(ring[:-1]+[(1,7.9)]))
        self.assertRaises(ValueError,audit.ring_key,ring+[ring[0]])
