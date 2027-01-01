"""An in-memory project. No real service, HTTP call, identity or token."""
from collections import Counter
import base64
import json
from types import SimpleNamespace
from unittest import TestCase,IsolatedAsyncioTestCase
import app_receipt
import casefile


class Journal(TestCase):
    def test_api_alias(self):
        agent=SimpleNamespace(pending_mutations=set())
        args=dict(b=18,a='check')
        self.assertTrue(app_receipt.reserve(agent,'x','board.addTask',args))
        self.assertFalse(app_receipt.reserve(agent,'x','board.addTask','{"a": "check", "b": 18}'))
        self.assertTrue(app_receipt.reserve(agent,'y','board.addTask',args))
        self.assertTrue(app_receipt.reserve(agent,'x','board.addTask',dict(a='check',b=19)))
        for method in ('getComment','list_attachments','findSchedule','read_item'):
            self.assertIsNone(app_receipt.fingerprint('x',method,args))

    def test_complete(self):
        self.assertTrue(app_receipt.complete({'total':1},[1],1))
        self.assertFalse(app_receipt.complete({'pagination':{'total':3}},[1],2))
        self.assertFalse(app_receipt.complete({'has_more':True},[1],2))
        self.assertFalse(app_receipt.complete({},[1,2],2))
        self.assertFalse(app_receipt.complete({},None,2))

    def test_bytes(self):
        reply={'file':{'content_base64':'QUJD'}}
        self.assertTrue(app_receipt.payload_matches(reply,b'ABC'))
        self.assertFalse(app_receipt.payload_matches(reply,b'ACB'))
        self.assertFalse(app_receipt.payload_matches(dict(reply,content_base64='QkFD'),b'BAC'))
        self.assertIsNone(app_receipt.payload_matches({},b'ABC'))


class Simulated:
    def __init__(self,fault):
        self.fault=fault
        self.files={}
        self.jobs={}
        self.count=Counter()

    def put(self,title,text):
        pk=len(self.jobs)+1
        self.jobs[pk]=dict(id=pk,project_id=4,status='New',subject=title,description=text)
        return self.jobs[pk].copy()

    async def call(self,name,args):
        q=args['request']
        op=name.split('_mcp_')[1]
        self.count[op]+=1
        data={}
        if op=='create_work_package':
            if self.fault=='before':raise OSError()
            obj=self.put(q['subject'],q['description'])
            if self.fault=='lost':raise OSError()
            if self.fault=='twice':self.put(q['subject'],q['description'])
            data={'work_package':obj}
        elif op=='list_work_packages':
            data={'work_packages':list(self.jobs.values())}
            if self.fault=='partial':data['has_more']=True
        elif op=='get_work_package':data={'work_package':self.jobs[q['work_package_id']]}
        elif op=='update_work_package':
            job=self.jobs[q['work_package_id']]
            job.update(status='Closed',description=q['description'])
            if self.fault=='lost':raise OSError()
        elif op=='list_statuses':data={'statuses':[dict(id=7,is_closed=True,name='Closed')]}
        elif op=='add_comment':
            if self.fault=='edit':self.jobs[q['work_package_id']]['description']='parallel review'
        elif op=='list_files':
            data={'files':([dict(path='/reports',name='reports')] if q['path']=='/' else
                          [dict(path=p,size=len(v)) for p,v in self.files.items()])}
        elif op=='upload_file':
            self.files[q['path']]=base64.b64decode(q['content_base64'])
            if self.fault=='corrupt':self.files[q['path']]=self.files[q['path']][::-1]
            if self.fault=='lost':raise OSError()
        elif op=='download_file':
            data={'content_base64':base64.b64encode(self.files[q['path']]).decode()}
        return json.dumps(data)


def bound(fault='none'):
    fake=Simulated(fault)
    tools={}
    for prefix,names in [('openproject','create_work_package list_work_packages get_work_package '
                              'update_work_package list_statuses add_comment'),
                         ('nextcloud','list_files upload_file download_file')]:
        for op in names.split():
            name=prefix+'_mcp_'+op
            tools[name]=(fake,dict(name=name))
    app=casefile.Workspace(SimpleNamespace(session=SimpleNamespace(instruction='test'),
                            mcp=tools,pending_mutations=set()))
    app.project=4
    app.jobs=[]
    app.actions=[]
    app.names={k:k for k in tools}
    return app,fake


class Deliveries(IsolatedAsyncioTestCase):
    async def test_saved_once(self):
        for fault in ('none','lost'):
            app,fake=bound(fault)
            for _ in range(2):
                obj=await app.add_task('Schedule','check records')
                self.assertEqual(obj['id'],1)
            self.assertEqual(fake.count['create_work_package'],1)
            with self.assertRaises(ValueError):await app.add_task('Schedule','check')
            self.assertEqual(fake.count['create_work_package'],1)

    async def test_no_retry(self):
        for fault in ('before','partial','twice'):
            app,fake=bound(fault)
            for _ in range(2):
                with self.assertRaises(ValueError):await app.add_task('Schedule','review')
            self.assertEqual(fake.count['create_work_package'],0 if fault=='partial' else 1)

    async def test_upload(self):
        for fault in ('none','lost','corrupt'):
            app,fake=bound(fault)
            async def post():return await app.file('/tmp/report.txt',b'ABC','reports')
            if fault=='corrupt':
                with self.assertRaises(ValueError):await post()
            else:self.assertEqual(await post(),'/reports/report.txt')
            with self.assertRaises(ValueError):await post()
            self.assertEqual(fake.count['upload_file'],1)

    async def test_close(self):
        for fault in ('none','lost','edit'):
            app,fake=bound(fault)
            case=fake.put('Design review','previous')
            if fault=='edit':
                with self.assertRaises(ValueError):await app.resolve(case,'recheck')
                self.assertEqual(fake.jobs[1]['description'],'parallel review')
                self.assertFalse(fake.count['update_work_package'])
            else:
                await app.resolve(case,'recheck')
                self.assertEqual(fake.jobs[1]['status'],'Closed')
                self.assertIn('previous',fake.jobs[1]['description'])
                with self.assertRaises(ValueError):await app.resolve(case,'recheck')
                self.assertEqual(fake.count['update_work_package'],1)
