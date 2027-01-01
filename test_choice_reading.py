from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
import hashlib
from types import SimpleNamespace
import json
import sys
import choice_reading as cr
import balance


class Translation(IsolatedAsyncioTestCase):
    def setUp(self):
        question='Total capacity is the per-unit rating times the number of sets. It must cover the demand.'
        self.question=question
        self.limit={"columns":{"a":["rating","A",.5],"n":["sets","1"],"d":["demand","A"]},
                    "left":"a*n","right":"d","sense":">=","unit":"A","tolerance":0}
        self.plan={"mode":"offers","objective":{"file":"bids.csv","by":["id"],"column":"price","unit":"USD"},
                   "checks":{"amp":self.limit},"incumbent":"old","read_again":{"amp":{"quote":question}}}
        self.data={'bids.csv':b'id,price,rating,sets,demand\nold,400,12,2,18\nadd,270,11,2,20\nlow,55,10,2,20\n',
                   '/files/r1.txt':question.encode()}
        async def read(path):return self.data[path]
        self.agent=SimpleNamespace(session=SimpleNamespace(read_file=read,instruction=question,time_left=lambda:600),
                                    path=str,finish_margin=30,exhausted=lambda:False)

    async def perform(self,comparison):
        async def consult(agent,purpose,evidence,limit,schema):
            for token in ('old,400','low,55','bids.csv','a*n','<=','>=','price'):
                self.assertNotIn(token,evidence)
            self.assertIn(self.question,evidence)
            return json.dumps({'expr':comparison})
        with patch.dict(sys.modules,{'engineering':SimpleNamespace(consult=consult)}):
            return await balance.perform(self.agent,json.dumps(self.plan))

    async def test_same(self):
        result,_=await self.perform('demand <= sets*rating')
        self.assertEqual(result['selected'],'add')
        self.assertEqual(result['reading'],'isolated clause check')
        self.assertTrue(result['confirmed'])

    async def test_mismatch_and_cancel(self):
        for text in ['demand >= sets*rating','rating*sets >= rating','sets * rating * 2 >= demand','']:
            with self.assertRaises(ValueError):await self.perform(text)

    async def test_expired(self):
        self.agent.delivery=SimpleNamespace(base='/files',clips={'E4':{
            'file':'r1.txt','sha256':hashlib.sha256(self.data['/files/r1.txt']).hexdigest(),'text':self.question}})
        self.plan['read_again']['amp']['excerpt']='E4'
        _,hashes=await self.perform('rating * sets >= demand')
        self.assertIn('/files/r1.txt',hashes)
        self.data['/files/r1.txt']+=b' revised'
        with self.assertRaisesRegex(ValueError,'changed'):await self.perform('rating * sets >= demand')

    async def test_unavailable(self):
        self.agent.session.instruction='Use superseding amendment R6'
        with self.assertRaisesRegex(ValueError,'exact untruncated'):await self.perform('rating * sets >= demand')
        self.agent.session.instruction=self.question
        self.agent.readings=6
        with self.assertRaisesRegex(ValueError,'budget'):await self.perform('rating * sets >= demand')

    async def test_issue_list(self):
        label='/files/document_register.csv'
        self.data[label]=b'file,status\nr1.txt,approved\n'
        row=dict(text=self.question,file='r1.txt',sha256=hashlib.sha256(self.question.encode()).hexdigest(),
                 _issue_stamps=[('document_register.csv',hashlib.sha256(self.data[label]).hexdigest())])
        self.agent.delivery=SimpleNamespace(base='/files',clips={'E4':row})
        self.plan['read_again']['amp']['excerpt']='E4'
        _,hashes=await self.perform('rating * sets >= demand')
        self.assertIn(label,hashes)
        self.data[label]+=b'r1.txt,void\n'
        with self.assertRaisesRegex(ValueError,'changed'):await self.perform('rating * sets >= demand')
        row['_check_issue']=True
        with self.assertRaisesRegex(ValueError,'unresolved'):await self.perform('rating * sets >= demand')

    def test_scales(self):
        for label in ('mm','cm','ft','in'):
            for power in (2,3,4):
                self.assertEqual(balance.scale([label+str(power)])[0],balance.scale([label])[0]**power)
        self.assertEqual(cr.quantity(['f','%']),'fraction')
        self.assertEqual(cr.quantity(['cold','degF']),'absolute K')
        self.assertEqual(cr.quantity(['heat','kW']),'W')
        m=cr.symbols({'j':['1day','s'],'i':['else','1'],'d':['row','A'],'f':['row%','A']})
        self.assertEqual(len(m),4)

    async def test_literal_orientation(self):
        self.question='The number of sets times their rating must be at least demand.'
        self.agent.session.instruction='Read the schedule. '+self.question
        self.plan['read_again']['amp']={'quote':self.question,'orientation':'headings'}
        result,_=await self.perform('demand >= sets * rating')
        self.assertEqual(result['selected'],'add')
        self.assertEqual(result['orientation_by_headings']['amp'],
                         dict(raw='>=',aligned='<=',left='demand',right='sets * rating'))
        # A reversal can be corrected, a different arithmetic expression cannot.
        with self.assertRaisesRegex(ValueError,'conflicts'):await self.perform('demand <= (sets+1)*rating')
        with self.assertRaisesRegex(ValueError,'sign convention'):await self.perform('-demand <= -rating*sets')
        with self.assertRaisesRegex(ValueError,'equality mismatch'):await self.perform('demand == rating*sets')
        self.limit['sense']='<='
        with self.assertRaisesRegex(ValueError,'conflicts'):await self.perform('demand >= rating*sets')

    def test_stripped_qualifier(self):
        q='The rating shall be at least demand'
        self.agent.session.instruction='If installed outdoors, '+q
        with self.assertRaisesRegex(ValueError,'start'):
            cr.locate(self.agent,dict(quote=q,orientation='headings'))
        self.agent.session.instruction=q+' except during start.'
        with self.assertRaisesRegex(ValueError,'end'):
            cr.locate(self.agent,dict(quote=q,orientation='headings'))
        with self.assertRaises(ValueError):cr.locate(self.agent,dict(quote=q,orientation=True))
