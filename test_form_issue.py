from unittest import TestCase
import io
import base64
import hashlib
from pathlib import Path
import tempfile
import zipfile
import form_issue as forms
from survey_package import inspect_project


class TablePlans(TestCase):
    def test_fill_by_label(self):
        template=[['Dispatch'],['Tag','Qty','kW'],['A',None,1.3],['B',None,None]]
        rows=[{'Qty':4,'kW':1.3,'Tag':'A'},{'kW':2,'Tag':'B','Qty':3}]
        keys,table,new=forms.shape(template,2,rows)
        self.assertEqual(keys,template[1])
        self.assertEqual(table,[('A',4,1.3),('B',3,2)])
        self.assertEqual(new,{(3,2):4,(4,2):3,(4,3):2})
        for bad in [rows[::-1],rows[:1],[dict(rows[0],distance=1),rows[1]],rows+[{'Tag':'C','Qty':1,'kW':float('inf')}]]:
            self.assertRaises(ValueError,forms.shape,template,2,bad)
        self.assertRaises(ValueError,forms.shape,[['A','A']],1,[{'A':1}])
        self.assertFalse(forms.same(False,0))
        self.assertFalse(forms.same('1',1))
        self.assertTrue(forms.same(1.,1))

    def test_cell_address(self):
        for j,s in [(1,'A'),(26,'Z'),(27,'AA'),(52,'AZ'),(100,'CV')]:
            self.assertEqual(forms.letters(j),s)

    def test_unknown_and_modified_template(self):
        x={'fill_template':'form/blank.xlsx','header':1,'sheets':{'A':[{'a':0}]},
           'original_base64':base64.b64encode(b'a').decode('ascii')}
        self.assertRaisesRegex(ValueError,'surveyed',forms.issue_form,x,{})
        self.assertRaisesRegex(ValueError,'changed',forms.issue_form,x,{'form/blank.xlsx':'z'})


class Forms(TestCase):
    def fixture(self):
        from openpyxl import Workbook
        wb=Workbook()
        s=wb.active
        s.title='Plant'
        s['A1']='Active scope'
        s.merge_cells('A1:D1')
        s.append(['ID','Duty','Cost','Ready'])
        s.append(['010'])
        s['B3'].number_format='0.00'
        wb.create_sheet('Guide')['A1']='Filled loads in kW'
        wb.create_sheet('Crew').append(['Team'])
        wb['Crew'].append(['Row'])
        return wb

    def request(self,wb):
        f=io.BytesIO()
        wb.save(f)
        wb.close()
        raw=f.getvalue()
        self.original=raw
        path='Owner/blank.xlsx'
        records=[dict(Ready=True,Cost=2.3,Duty=3.1,ID='010'),
                 dict(Ready=False,Cost=-1,Duty=0,ID='=2+2')]
        spec=dict(fill_template=path,header=2,sheets={'Plant':records,'Crew':[dict(Row='T-09')]},
                  original_base64=base64.b64encode(raw).decode('ascii'))
        return spec,{path:hashlib.sha256(raw).hexdigest()}

    def test_preserve(self):
        import openpyxl
        spec,key=self.request(self.fixture())
        raw=forms.issue_form(spec,key)
        with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(io.BytesIO(self.original)) as old:
            diff={name for name in z.namelist() if z.read(name)!=old.read(name)}
            self.assertEqual(diff,{'xl/worksheets/sheet1.xml','xl/worksheets/sheet3.xml'})
        w=openpyxl.load_workbook(io.BytesIO(raw))
        self.assertEqual(w.sheetnames,['Plant','Guide','Crew'])
        s=w['Plant']
        self.assertEqual(s['B4'].number_format,'0.00')
        self.assertEqual(s['A4'].value,'=2+2')
        self.assertEqual(s['A4'].data_type,'s')
        self.assertEqual(str(s.merged_cells),'A1:D1')
        self.assertIs(s['D4'].value,False)
        self.assertEqual(w['Guide']['A1'].value,'Filled loads in kW')
        self.assertEqual(w['Crew']['A3'].value,'T-09')
        w.close()

    def test_refusals(self):
        for error in ('hidden','formula','merge','protected','booklock','external','duplicate','extra'):
            wb=self.fixture()
            s=wb['Plant']
            if error=='hidden':wb['Guide'].sheet_state='hidden'
            if error=='formula':s['B3']='=SUM(C3,3)'
            if error=='merge':s.merge_cells('A4:C4')
            if error=='protected':s.protection.sheet=True
            if error=='booklock':wb.security.lockStructure=True
            if error=='external':s['A1'].hyperlink='https://example.invalid'
            if error=='duplicate':s['C2']='Duty'
            if error=='extra':s['E6']='previous total'
            with self.subTest(error=error):
                self.assertRaises(ValueError,forms.issue_form,*self.request(wb))

    def test_survey(self):
        spec,key=self.request(self.fixture())
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            (root/'Owner').mkdir()
            (root/spec['fill_template']).write_bytes(self.original)
            for name in ['load.xlsx','blank_retired.xlsx','template-password.xlsx']:
                (root/name).write_bytes(self.original)
            survey=inspect_project(root,root/'out'/'result.zip')
            self.assertEqual(survey['form_digests'],key)
