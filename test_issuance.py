"""Independent checks for uncertainty limits, source readings and the issue copy."""
from copy import deepcopy
from decimal import Decimal
import io
import json
import math
import random
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import openpyxl
from scipy.optimize import linprog

import civil
import exports
import plume
import recordset
import revision_issue
import robust
import workbench
import quantities
import balance
from harness import Proofline
from test_proofline import Fake


class Limits(unittest.TestCase):
    def test_engineering_units(self):
        for a,u,b,v in [(1,'psi',144,'psf'), (5,'ksi',720,'ksf'),
                        (2,'yd3',54,'ft3'),(1,'acre_ft',43560,'ft3'),(2,'cfs',120,'cfm'),
                        (1,'kip_ft',12,'kip_in'),(1,'kN_m',1000,'N_m'),(10,'mm2',0.00001,'m2'),
                        (5,'US_gpm',5,'US_gal/min'),(1,'kWh',3.6,'MJ'),
                        (32,'degF',0,'degC'),(-40,'degC',-40,'degF'),(0,'degC',273.15,'K'),
                        (18,'delta_degF',10,'delta_K'),(25,'delta_degC',45,'delta_degF')]:
            self.assertTrue(quantities.compare(a,u,b,v,0,'transfer')['ok'])
            self.assertTrue(quantities.compare(b,v,a,u,0,'return')['ok'])
        for u,v in [('degC','delta_degC'),('N_m','J'),('lbm','lbf'),('degF','W'),('ksf','kip')]:
            with self.assertRaises(ValueError):quantities.compare(0,u,0,v,0,'wrong reference')
        with self.assertRaises(ValueError):quantities.compare(0,'degC',-1,'K',300,'below zero')
        with self.assertRaises(ValueError):balance.scale(['degC'])
        self.assertEqual(balance.scale(['ksi','in2']),balance.scale(['kip']))
        self.assertEqual(balance.scale(['cfm','min']),balance.scale(['ft3']))
        self.assertEqual(balance.scale(['W/delta_K','delta_degC']),balance.scale(['W']))

    def test_radius_against_primal(self):
        # The independent LP asks for the least total shock needed to consume the slack.
        rng=random.Random(3107)
        for _ in range(120):
            n=rng.randrange(2,13)
            products=[rng.randrange(16)*rng.random() for _ in range(n)]
            allowance=rng.random()*sum(products)
            if not 0<allowance<sum(products):continue
            test=robust.threshold(dict(enumerate(products)),allowance)
            result=linprog([1.]*n,A_ub=[[-x for x in products]],b_ub=[-allowance],bounds=(0.,1.))
            self.assertTrue(result.success)
            self.assertAlmostEqual(result.fun,test['max_gamma'],places=7)
            self.assertAlmostEqual(robust.penalty(products,test['max_gamma']),allowance,places=7)
            self.assertFalse(test['box_safe'])

    def test_threshold_edges(self):
        d={'a':3.,'b':0.,'c':3.}
        self.assertEqual(robust.threshold(d,3.)['max_gamma'],1)
        self.assertEqual(robust.threshold(d,4.5)['max_gamma'],1.5)
        self.assertTrue(robust.threshold(d,6.)['box_safe'])
        self.assertEqual(robust.threshold(d,6.)['max_gamma'],3)
        self.assertIsNone(robust.threshold(d,-1.)['max_gamma'])
        self.assertEqual(robust.threshold({'a':0.},0.)['max_gamma'],1)
        with self.assertRaises(ValueError):robust.threshold({'x':-3.},0.)

    def test_both_sides(self):
        sol=robust.solve(dict(variables={'x':{'min':2,'max':2}},
            rows=[dict(id='load',a={'x':4},min=7,max=16,radius={'x':2},gamma=0.25),
                  dict(id='cost',a={'x':4},max=10,radius={'x':2},gamma=0.1),
                  dict(id='clear',a={'x':4},min=4,radius={'x':2})]))
        self.assertEqual(sol['full_box_rows'],1)
        a,b=sol['least_reserve']
        self.assertEqual((a['id'],a['side'],a['additional_gamma']),('load','lower',0.))
        self.assertEqual((b['id'],b['side'],b['max_gamma']),('cost','upper',0.5))

    def test_depth(self):
        for k in range(65):
            h=Decimal(64)
            drop=Decimal(k)
            left=civil.head_sensitivity(h,drop)
            self.assertAlmostEqual(float(left),1-math.pow((64-k)/64,1.5),places=13)
        with self.assertRaises(ValueError):civil.head_sensitivity(Decimal(1),Decimal(2))

    def test_residuals(self):
        source=('Iter 1-3: startup. Iter 4–12: variation from 0.0006 to 0.001 (Ux initial residual) '
                'and 1E-7 to 3e-7 (p initial residual)')
        result=plume.residual_bands(source)
        self.assertIn('1.67×',result)
        self.assertIn('3.00×',result)
        self.assertIn('No paired',plume.residual_bands(source.replace('Ux','Uy')))
        with self.assertRaises(ValueError):plume.residual_bands(source.replace('1E-7','2E-6'))


class Geometry(unittest.TestCase):
    def test_reopened_geometry(self):
        doc={'units':'mm','layers':{'GRID':7},'entities':[
            {'type':'CIRCLE','layer':'GRID','x':0,'y':0,'radius':75},
            {'type':'TEXT','layer':'GRID','text':'B1','height':2,'x':-3,'y':5},
            {'type':'LINE','layer':'GRID','points':[[0,0],[1,1]]},
            {'type':'LWPOLYLINE','layer':'GRID','points':[[1,0],[0,2],[0,0]],'closed':True}]}
        raw=workbench.drawing('site.dxf',doc)
        for i,key,val in [(0,'radius',76),(0,'y',1),(1,'height',2.1),(1,'x',55),
                          (2,'points',[[0,0],[1,1.0002]]),(3,'closed',False),
                          (3,'points',[[1,0],[0,2.1],[0,0]])]:
            expected=deepcopy(doc)
            expected['entities'][i][key]=val
            with self.assertRaises(ValueError):workbench.check_drawing(raw,expected,4)
        d=recordset.dxf(raw)
        polyline=list(d.modelspace())[-1]
        polyline.dxf.elevation=0.004
        with self.assertRaises(ValueError):workbench.check_drawing(exports.drawing(d),doc,4)

    def test_template(self):
        book=openpyxl.Workbook()
        book.active.title='Tags'
        book.active.append(['Tag','Count'])
        page=book.create_sheet('instructions')
        page.append(['How to fill'])
        page.append(['Add lines'])
        buf=io.BytesIO()
        book.save(buf)
        raw=buf.getvalue()
        with self.assertRaises(ValueError):
            exports.schedule(raw,{'Tags':[('X',7)]},guide=['only one'])
        data=exports.schedule(raw,{'Tags':[('X',7)]},guide=['Issue','One tag'])
        issued=recordset.sheets(data)
        self.assertEqual(tuple(issued['Tags'][1]),('X',7))
        self.assertEqual(issued['instructions'][0][0],'Issue')

    def test_callout(self):
        c=SimpleNamespace(name='C17',view='3',sheet='M-10',new='M-91',add=True)
        g=SimpleNamespace(all={'M-91':SimpleNamespace(title='PIPE SUPPORT')})
        action=revision_issue.work_order(c,g)
        for k in ('M-10','M-91','PIPE SUPPORT'):self.assertIn(k,action)


class EndOfTask(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from test_staged import memory_files
        memory_files(self)

    async def test_last_check_coverage(self):
        a=Proofline(Fake())
        a.session.instruction='Please save output/note.md and output/set.zip with the results.'
        a.add_support()
        a.files={'/app/output/note.md':dict(ok=True,sha='a')}
        a.snapshot=AsyncMock(return_value=a.files)
        self.assertIn('set.zip',await a.audit())
        self.assertEqual(await a.audit(),'')
        self.assertEqual(a.reviews,1)

    async def test_version_readback_after_the_final_edit(self):
        a=Proofline(Fake())
        key='/app/note.pdf'
        a.files={key:dict(ok=True,sha='a')}
        a.snapshot=AsyncMock(return_value=deepcopy(a.files))
        self.assertEqual(await a.last_check('OK'),'OK')
        a.session.time_left=lambda:20
        self.assertIn('No time',await a.last_check('OK'))
        self.assertEqual(a.snapshot.await_count,1)
        a.session.time_left=lambda:110
        a.snapshot=AsyncMock(return_value={key:dict(ok=True,sha='b')})
        msg=await a.last_check('OK')
        self.assertIn('earlier test no longer confirms',msg)
        self.assertIn(key,msg)
        self.assertEqual(a.files,{})
        a.files={key:dict(ok=True,sha='a')}
        a.snapshot=AsyncMock(side_effect=RuntimeError())
        self.assertIn('unavailable',await a.last_check(None))

    async def test_observation_does_not_repeat_or_suppress_work(self):
        a=Proofline(Fake())
        a.perform_tool=AsyncMock(return_value='exactly the same')
        a.expected=['/app/report']
        a.delivery_progress=AsyncMock(return_value=' current')
        for i in range(3):
            text=await a.run_tool('read_file',{'path':'x'})
            self.assertEqual('same evidence' in text,i==2)
        self.assertEqual(a.perform_tool.await_count,3)
        self.assertEqual(a.delivery_progress.await_count,1)
        a.started_with=1200
        a.session.time_left=lambda:50
        msg=await a.run_tool('verify_delivery',{})
        self.assertIn('Controller checkpoint',msg)
        self.assertEqual(a.phase,3)
        self.assertEqual(a.delivery_progress.await_count,1)
        self.assertEqual(a.perform_tool.await_count,4)

    async def test_optimizer_writes_small_result(self):
        a=Proofline(Fake())
        data=json.dumps(dict(variables={'x':{'max':5,'cost':2}},rows=[dict(a={'x':2},min=3)])).encode()
        files={'/app/x.json':data}
        async def save(k,v):files[k]=v
        a.session.write_file=save
        async def read(k):return files[k]
        a.session.read_file=read
        status=await workbench.run(a,'optimize','x.json','y.json')
        self.assertIn('Reopened',status)
        self.assertEqual(json.loads(files['/app/y.json'])['values'],{'x':2})

    async def test_equipment_settings_round_trip(self):
        import sampling_grid as clock,office
        timing=clock.choose(1,1,.1,2,10)
        args=dict(application='mockSolver',startFrom='startTime',startTime='0',stopAt='endTime',
                  endTime='2.10',deltaT='0.002',adjustTimeStep='yes',maxCo='0.8',maxDeltaT='0.1',
                  writeControl='adjustableRunTime',writeInterval='0.1000')
        block=clock.block(args,timing)
        m=office.Memo('Verification of controls')
        m.add('Recorded controls',block)
        data=office.render(m)
        rows=recordset.word(data).splitlines()
        picked='\n'.join(row for row in rows if row.endswith(';'))
        self.assertEqual(clock.read_block(picked),args)

    async def test_source_and_decision(self):
        from test_networks import fixture
        x=fixture()
        a=Proofline(Fake())
        async def read(k):return json.dumps(x).encode()
        a.session.read_file=read
        result=json.loads(await workbench.run(a,'network','board.json'))
        self.assertEqual(result['assessment']['status'],'violation')
        self.assertIn('violation',await workbench.network_review(a))
        x['links'][0]['limit']=5
        self.assertIn('source changed',await workbench.network_review(a))
        again=json.loads(await workbench.run(a,'network','board.json'))
        self.assertEqual(again['assessment']['status'],'within')
        self.assertNotEqual(again['source_sha256'],result['source_sha256'])
        self.assertEqual('',await workbench.network_review(a))
        del x['links'][0]['limit']
        del x['nodes']['A']['min']
        await workbench.run(a,'network','board.json')
        self.assertIn('no_limits',await workbench.network_review(a))


if __name__=='__main__':unittest.main()
