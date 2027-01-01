"""Positive and adversarial unit controls on drawing-space ownership."""
import unittest
from pageviews import Frame,locate,owner,kind,extent,outline


class Drawings(unittest.TestCase):
    def setUp(self):
        # The second caption is closer to points in the right of a tall drawing.
        self.labels={'top':(4,-5),'high':(122,145),'low':(122,-5)}
        self.frames=[Frame(0,0,100,300),Frame(120,0,270,130),Frame(120,150,270,300)]

    def test_registration(self):
        mapping=locate(self.labels,self.frames[::-1]+[self.frames[0]])
        self.assertEqual(list(mapping),list(self.labels))
        callouts=[((220,230),(210,209),(248,224)),((78,200),(76,190),(94,194))]
        self.assertEqual([owner(mapping,*pts) for pts in callouts],['high','top'])
        self.assertEqual([owner(mapping,*pts) for pts in callouts[::-1]],['top','high'])

    def test_overlapping(self):
        with self.assertRaises(ValueError):locate({'A':(9,8),'B':(90,8)},
                              [Frame(0,10,100,130),Frame(85,10,186,117)])
        easy=locate(self.labels,self.frames)
        for pts in [[(101,13)],[(187,118),(197,162)],[(60,22),(155,32)],[]]:
            with self.assertRaises(ValueError):owner(easy,*pts)
        with self.assertRaises(ValueError):locate({'X':(10,11)},[Frame(15,9,175,97)])

    def test_rotation_and_units(self):
        rotated=outline([0,2,-2,0,100,100],[6,5,12,16])
        self.assertEqual(rotated,Frame(58,112,90,136))
        self.assertIsNone(outline([1,.029,1,1,100,200],[6,5,12,16]))
        q={'/Rect':[0,0,74,38],'/RD':[1,1,1,1],
           '/Vertices':[1,1,73,1,73,37,1,37,1,1]}
        bounds,area=extent(q,2)
        self.assertEqual(bounds,Frame(1,1,73,37))
        self.assertEqual(area,2)
        q['/Vertices'][3]=2
        q['/Vertices'][5]=36
        q['/Vertices'][7]=36
        with self.assertRaises(ValueError):extent(q,2)
        del q['/RD']
        self.assertAlmostEqual(extent(q,2)[1],35/18,places=5)

    def test_colours(self):
        for color in [[],[1,0],[.5,.51,.5],[1,1,0],[1,0,float('nan')],[-.3,1,.2]]:
            with self.assertRaises(ValueError):kind(color)
        self.assertEqual(kind([.1,.8,.2]),'ADDITION')
        self.assertEqual(kind([.2,.1,.7]),'CLARIFICATION')
        self.assertEqual(kind([.85,.1,.1]),'DELETION')
