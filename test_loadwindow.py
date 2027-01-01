from unittest import TestCase
from datetime import datetime,timedelta
from loadwindow import profile,event,decision


class Feeder(TestCase):
    def setUp(self):
        self.items=[('Feeder AT-7 15 min kW',''),('Interval','Power')]
        for i in range(96*3):
            stamp=datetime(2028,2,27)+timedelta(minutes=i*15)
            self.items.append((stamp,710+(i%7)))
        self.items[2+39]=(self.items[2+39][0],115)
        self.items[2+40]=(self.items[2+40][0],680)
        self.items[2+64]=(self.items[2+64][0],129)
        self.items[2+42]=(self.items[2+42][0],None,'Planned switching')
        self.runone=lambda items:profile(items,datetime(2028,3,7),'AT-7',600,960)

    def test_solar_and_prior(self):
        p=self.runone(self.items)
        self.assertEqual(p.full,288)
        self.assertEqual(p.day[0],680)
        self.assertEqual(p.day[-1],43)
        self.assertEqual(p.all_hours[0],115)
        self.assertEqual(p.closed[0],129)
        self.assertEqual((p.count,p.inclusive,p.excluded),(71,74,1))
        self.assertEqual((p.day_count,p.month), (3,[('2028-02',71,680)]))
        self.assertFalse(p.latest_year)
        self.assertEqual(decision(.68,p.day[0]),(True,0.,100.))
        self.assertEqual(decision(.68,0),(False,-680.,None))

    def test_missing_evidence(self):
        for items in [self.items[:-4]+self.items[-3:], self.items+self.items[-1:],
                      [('Feeder AT-71 15 min kW','')]+self.items[1:],
                      self.items[:10]+[(self.items[10][0],float('nan'))]+self.items[11:]]:
            with self.assertRaises(ValueError):self.runone(items)
        self.assertEqual(event(['No known feeder outage']),'')
        self.assertEqual(event(['Weekend planned switching']),'switching')
        with self.assertRaises(ValueError):event(['outage cancelled'])
