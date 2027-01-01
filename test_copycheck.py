import io
import unittest
import zipfile
import copycheck as cc


ASK='For every asset_id copy demand_kW from inputs/load.csv to demand_W in tables/panel.csv. Preserve class verbatim.'
SRC=b'asset_id,demand_kW,class\n002,0.72,a\n001,1.1,b\n'
DST=b'asset_id,demand_W,class\n001,1100,b\n002,720,a\n'


def run(request=ASK,src=SRC,dst=DST):
    rule,=cc.claims(request,['inputs/load.csv'],['tables/panel.csv'],'/workspace')
    return cc.review(rule,cc.read(rule.source,src),cc.read(rule.member,dst))


class Readback(unittest.TestCase):
    def test_scale_and_reordering(self):
        r=run()
        self.assertEqual((r['different'],r['compared'],r['first_extra'] if r['extra'] else ''),(0,2,''))
        self.assertEqual(r['fields'],[['demand_kW','demand_W']])

    def test_scoped_changes_are_not_identity_checks(self):
        for suffix in [' multiplied by two',' for zone 7',' where live',' less losses',
                       ' for active stations',' with calibration',' subject to capacity review']:
            q=ASK.split('. Preserve')[0].rstrip('.')+suffix+'.'
            found=list(cc.claims(q,['inputs/load.csv'],['tables/panel.csv'],'/workspace'))
            if found:
                self.assertIsNone(cc.review(found[0],cc.read('a.csv',SRC),cc.read('b.csv',DST)))

    def test_totals_match_wrong_record(self):
        r=run(dst=b'asset_id,demand_W,class\n001,720,b\n002,1100,a\n')
        self.assertEqual(r['different'],2)
        self.assertEqual(r['first'],dict(key='001',source_record=2,output_record=1,
            fields=['demand_kW','demand_W'],original='1.1',saved='720'))

    def test_literal_scope(self):
        q='For each asset_id copy class from load.csv to panel.csv.'
        r=run(q,dst=DST.replace(b'002,720,a',b'002,720,b'))
        self.assertEqual(r['different'],1)
        r=run(q,dst=DST.replace(b'002,720,a',b'2,720,a'))
        self.assertEqual((r['first_missing'],r['first_extra']),('002','2'))
        r=run('Copy class by asset_id from load.csv to panel.csv.',dst=DST.replace(b'002,720,a',b'2,720,a'))
        self.assertNotIn('missing',r)
        self.assertEqual((r['scope'],r['compared']),('intersection',1))

    def test_unmeasured_and_ambiguous(self):
        with self.assertRaises(ValueError):run(dst=DST.replace(b'001,',b'002,'))
        self.assertEqual(run(dst=DST.replace(b'1100',b'=1100'))['unreadable'],1)
        self.assertIsNone(run(ASK.replace('asset_id','panel_key')))
        self.assertIsNone(run(ASK.replace('_W ','_N '),dst=DST.replace(b'_W',b'_N')))
        self.assertIsNone(run(ASK.replace('asset_id','asset_id and code'),
            src=SRC.replace(b'class',b'code'),dst=DST.replace(b'class',b'code')))
        self.assertEqual(cc.unit_field('group_1'),('group_1',None))

    def test_no_inferred_claim(self):
        names=['inputs/load.csv']
        for prefix in ['Do not copy','Optional example. Never copy','Use another file instead of copy',
                       'Recalculate','You may copy','Except for this selection copy','Round and copy']:
            q=prefix+' demand_kW by asset_id from load.csv to panel.csv.'
            with self.subTest(q):
                self.assertEqual(list(cc.claims(q,names,['panel.csv'],'/workspace')),[])
        q='Copy class from load.csv to panel.csv by asset_id.'
        for a,b in [(names+['alt/load.csv'],['panel.csv']),(names,['panel.csv','x/panel.csv']),
                    (names+['panel.csv'],['panel.csv']),(names,['other.csv'])]:
            self.assertEqual(list(cc.claims(q,a,b,'/workspace')),[])


class Intake(unittest.IsolatedAsyncioTestCase):
    async def test_saved_bytes_and_paths(self):
        class Session:
            calls=[]
            async def read_file(self,path):
                self.calls.append(path)
                return SRC
        reply=io.BytesIO()
        with zipfile.ZipFile(reply,'w') as archive:
            archive.writestr('tables/panel.csv',DST.replace(b'1100',b'110'))
            archive.writestr('unused.txt','Nothing to do.')
        session=Session()
        async def scan(request,name):
            return await cc.study(session,'/workspace',[[name,len(SRC)]],request,reply.getvalue())
        result=await scan(ASK,'inputs/load.csv')
        self.assertIn('110',cc.notice(result))
        self.assertEqual(len(result['archive_sha256']),64)
        self.assertEqual(result['observed'][0]['different'],1)
        for f in ('../load.csv','/load.csv','inputs/../load.csv','.folder/load.csv'):
            self.assertEqual(await scan(ASK.replace('inputs/load.csv',f),f),{})
        self.assertEqual(session.calls,['/workspace/inputs/load.csv'])
