from decimal import Decimal as D
from itertools import product
from statistics import mean
import unittest

from comparison import band,comparison,drop_one,usage,point,keys


class Sensitivity(unittest.TestCase):
    def test_artifact_retry_requires_one_completed_grade(self):
        import json,tempfile
        from pathlib import Path
        from kit_delta import collect,MODELS
        with tempfile.TemporaryDirectory() as where:
            def save(name,**changes):
                t=dict(id='a',status='ok',kind='ok',score=.5,measured=True,artifact='a',tokens=None)
                t.update(changes)
                p=Path(where)/name
                p.write_text(json.dumps(dict(model='openai-compatible/'+MODELS['M'],
                                  judge_model=MODELS['Q'],artifacts=True,tasks=[t])))
                return p
            def read(*files):
                return collect(files,'M','Q',{'a'},True)['a']['score']
            first=save('missing',measured=False,kind='grader failed',status='grader failed: format',score=0)
            done=save('done')
            self.assertEqual(read(first,done),.5)
            for args in [(first,),(done,first),(done,done),(save('other',measured=False),done)]:
                self.assertRaises(ValueError,read,*args)

    def test_signed_gap_can_cancel(self):
        from comparison import actor_gap
        records={('a','M'):dict(current_M='1',current_Q='0.5'),
                 ('a','Q'):dict(current_M='0',current_Q='0.5'),
                 ('b','M'):dict(current_M='0',current_Q='0.5'),
                 ('b','Q'):dict(current_M='0.75',current_Q='0.5')}
        table=actor_gap(['a','b'],records,['a'])
        self.assertEqual(table[0][4], D('.125'))
        self.assertEqual(table[1][5], 4)
        self.assertEqual(table[2][5], -3)
        self.assertEqual(table[2][6], D(3)/7)
        self.assertEqual(table[3][5:],['undefined','undefined'])
        self.assertRaises(ValueError,actor_gap,['a','b'],records,['a','b'])

    def test_delivery_continuation(self):
        from pathlib import Path
        import json,sys,tempfile
        from unittest.mock import patch,Mock
        with patch.dict(sys.modules,{'screen':Mock()}):
            import read_outputs
        with tempfile.TemporaryDirectory() as folder, patch.object(read_outputs,'audit',return_value='checked'):
            a,b=[Path(folder)/f'run{n}' for n in (1,2)]
            a.mkdir()
            b.mkdir()
            def write(root,items):
                (root/'results.json').write_text(json.dumps(dict(tasks=items)),encoding='utf-8')
            def read(*roots):return read_outputs.runs(roots,folder)
            x=dict(id='x',score=0,measured=True)
            y=dict(x,id='y',score=.5)
            pending=dict(id='y',score=0.,tokens=None,seconds=None,status='not run',measured=False)
            write(a,[x,pending])
            write(b,[y])
            self.assertEqual(read(a,b),{'x':'checked','y':'checked'})
            self.assertRaises(ValueError,read,a)
            self.assertRaises(ValueError,read,b,a)
            self.assertRaises(ValueError,read,a,b,b)
            for bad in [y,dict(pending,status='timeout'),dict(pending,tokens=123)]:
                write(a,[x,bad])
                self.assertRaises(ValueError,read,a,b)

    def test_strict_resume(self):
        from pathlib import Path
        import json,tempfile
        from kit_delta import collect,MODELS
        with tempfile.TemporaryDirectory() as folder:
            a,b=[Path(folder)/f'{n}.json' for n in (1,2)]
            def write(f,items):
                f.write_text(json.dumps(dict(model='openai-compatible/'+MODELS['M'],
                                       judge_model=MODELS['M'],tasks=items)),encoding='utf-8')
            def read(*files):return collect(files,'M','M',{'x','y'})
            x=dict(id='x',score=0.,seconds=4.,tokens=dict(input=100,output=10),status='ok',measured=True)
            y=dict(x,id='y',score=.5)
            pause=dict(id='y',score=0.,tokens=None,seconds=None,status='not run',measured=False)
            write(a,[x,pause])
            write(b,[y])
            self.assertRaises(ValueError,read,a)
            self.assertEqual(read(a,b)['x']['score'],0.)
            retried=dict(y,status='ok; graded again from its deliverables',kind='ok',reward=.5)
            write(b,[retried])
            self.assertEqual(read(a,b)['y']['score'],.5)
            for wrong in (dict(retried,kind='grader failed'),dict(retried,reward=.4),
                          dict(retried,measured=False),dict(retried,status='ok; unknown')):
                write(b,[wrong])
                self.assertRaises(ValueError,read,a,b)
            write(b,[y])
            self.assertRaises(ValueError,read,b,a)
            for bad in [y,dict(pause,status='timeout'),dict(pause,tokens=x['tokens'])]:
                write(a,[x,bad])
                self.assertRaises(ValueError,read,a,b)

    def test_domain_dispatch(self):
        from comparison import ordinary
        from kit_delta import NINE
        base=dict(input_tokens=34,output_tokens=4,cached_input=2,agent_seconds=5,reported_tokens=38)
        tasks={k:('checks','1') for k in NINE}
        data={(t,actor):dict(base,current_M='.45') for t,actor in product(tasks,'MQ')}
        runs=[dict(base,task=t,actor=actor,method=arm,score=('0' if arm=='earlier' else '.2'))
              for t,actor,arm in product(tasks,'MQ',('earlier','candidate'))]
        groups,deltas=ordinary(tasks,data,runs)
        self.assertEqual(len(groups),6)
        m_only=[r for r in runs if r['actor']=='M']
        self.assertEqual(ordinary(tasks,data,m_only),(groups[:3],deltas[:2]))
        self.assertRaises(ValueError,ordinary,tasks,data,m_only[:-1])
        self.assertEqual(groups[0][2:], [9,0,0,342,45])
        self.assertEqual(deltas[0][2:],[9,0,0,D('.2'),D('.2'),D('.2')])
        self.assertEqual(deltas[1][2:],[9,0,0,D('.25'),D('.25'),D('.25')])
        self.assertRaises(ValueError,ordinary,tasks,data,runs[1:])
        self.assertRaises(ValueError,ordinary,tasks,data,runs+[runs[0]])

    def test_judge_assignments(self):
        cases=[(1,1),(3,-5),(-2,6),(-3,-8),(0,0)]
        options=[tuple(D(k)/10 for k in pair) for pair in cases]
        exhaustive=[mean(v) for v in product(*options)]
        self.assertEqual(band(options),(min(exhaustive),max(exhaustive)))
        for v in [q for q in product(*options)]:
            removed=[mean(v[:i]+v[i+1:]) for i in range(len(v))]
            self.assertEqual(drop_one(v),(min(removed),max(removed)))

    def test_one_judge_across_actors(self):
        spec={'one','two'}
        dif={('one','M'):(D('.5'),D('-.3')),('one','Q'):(D('-.3'),D('.5')),
             ('two','M'):(D('.1'),D('.2')),('two','Q'):(D('0'),D('.1'))}
        data,wins=comparison(spec,dif)
        self.assertEqual((data[2]['lower'],data[2]['upper']),(D('.075'),D('.125')))
        self.assertEqual(wins[-1],['both',0,0,0,0,2])

    def test_bad_values(self):
        r=dict(agent_seconds=7,input_tokens=20,cached_input=3,output_tokens=4,reported_tokens=24)
        self.assertEqual(usage(r),(7,20,3,4,24))
        self.assertRaises(ValueError,usage,{**r,'reported_tokens':27})
        self.assertRaises(ValueError,usage,{**r,'cached_input':22})
        self.assertRaises(ValueError,point,{'x':'NaN'},'x')
        self.assertRaises(ValueError,keys,[{'t':'A'},{'t':'A'}],'t')
