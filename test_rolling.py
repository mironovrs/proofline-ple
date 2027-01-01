from fractions import Fraction as F
import unittest

import rolling


class Excursions(unittest.TestCase):
    def test_interior_and_discrete(self):
        rows=[(0,10,0,100),(10,20,100,0)]
        ans=rolling.envelope(rows,(0,20),6)
        self.assertEqual(ans['maximum'],(510,7))
        self.assertEqual(ans['total'],1000)
        self.assertEqual(ans['minimum'],(180,0))
        snap=rolling.envelope(rows,(0,20),6,5)
        self.assertEqual(snap['maximum'],(470,5))
        self.assertEqual(rolling.envelope(rows,(0,20),20)['minimum'],(1000,0))
        self.assertEqual(rolling.envelope(rows,(0,20),6,20)['maximum'],(180,0))

    def test_overlap_idle_and_jump(self):
        rows=[(-4,1,-2,-2),(0,1,1,1),(0,3,-3,-3),(3,4,0,3)]
        ans=rolling.envelope(rows,(-5,7),1)
        self.assertEqual(ans['minimum'],(-4,0))
        self.assertEqual(ans['maximum'],(F(3,2),3))
        self.assertEqual(ans['total'],F(-33,2))
        with self.assertRaises(ValueError):
            rolling.envelope(rows,(0,5),1)
        for width in [0,-1,13]:
            with self.assertRaises(ValueError):
                rolling.envelope(rows,(-5,7),width)

    def test_capacity_join(self):
        self.plan=dict(mode='window',left=dict(file='events.csv',by=['node'],id='job',start='from',
            finish='to',rate='p',end_rate='q',unit='kW'),right=dict(file='billing.csv',by=['id'],
            limit='cap',unit='kWh'),time='min',width=6,horizon=[0,20],sense='<=',measure='amount')
        p=self.plan
        files={'billing.csv':b'id,cap\n01,8.4\n1,4.0\n',
               'events.csv':b'node,job,from,to,p,q\n01,a,0,10,0,100\n1,b,0,15,20,20\n01,b,10,20,100,0\n'}
        x=rolling.query(p,files)
        self.assertFalse(x['ok'])
        self.assertEqual((x['key'],x['start'],x['finish'],x['observed'],x['margin']),(('01',),7.,13.,8.5,-.1))
        self.assertEqual(x['sample'],['a','b'])
        self.assertTrue(rolling.query(p|dict(step=5),files)['ok'])
        self.assertTrue(rolling.query(p|dict(tolerance=.1),files)['ok'])
        self.assertFalse(rolling.query(p|dict(sense='>='),files)['ok'])
        for bad in [dict(measure='average'),dict(width=0),dict(step=None)]:
            with self.assertRaises(ValueError):
                rolling.query(p|bad,files)
        q=p|dict(measure='average',right=p['right']|dict(unit='kW'))
        self.assertEqual(rolling.query(q,files)['observed'],85.)
        for k in files:
            with self.assertRaises(ValueError):
                rolling.query(p,files|{k:files[k]+files[k].splitlines()[1]+b'\n'})


class RollingIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_source_pins(self):
        import balance,hashlib,json
        from types import SimpleNamespace
        files={'billing.csv':b'cap\n56\n','events.csv':b'id,a,b,start,end\nX,0,40,0,120000\n'}
        reads=[]
        async def read(path):
            reads.append(path)
            return files[path]
        agent=SimpleNamespace(session=SimpleNamespace(read_file=read),path=str)
        p=dict(mode='window',left=dict(file='events.csv',by=[],id='id',start='a',finish='b',
                    rate='start',end_rate='end',unit='W'),right=dict(file='billing.csv',by=[],limit='cap',
                    unit='kW'),horizon=[0,80],time='min',width=20,sense='<=',measure='average')
        v,h=await balance.perform(agent,json.dumps(p))
        self.assertEqual((v['observed'],v['start'],v['finish'],v['ok']),(90.,20.,40.,False))
        self.assertEqual(reads,['events.csv','billing.csv'])
        self.assertEqual(h,{k:hashlib.sha256(a).hexdigest() for k,a in files.items()})
        files['billing.csv']=b'cap\n31\n'
        q,d=await balance.perform(agent,json.dumps(p|dict(measure='amount',
                                  right=p['right']|dict(unit='kWh'))))
        self.assertTrue(q['ok'])
        self.assertEqual(q['observed'],30.)
        self.assertNotEqual(d,h)
