"""Synthetic schedule controls, all generated with the Python standard library."""
from pathlib import Path
import tempfile
import unittest
import zipfile
import task_writer as tw


def sample_book(path,tail=''):
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('xl/workbook.xml','<book xmlns:r="r"><sheet r:id="r1" name="Duty"/></book>')
        z.writestr('xl/_rels/workbook.xml.rels','<rels><rel Id="r1" Target="worksheets/s1.xml"/></rels>')
        z.writestr('xl/worksheets/s1.xml','''<worksheet><sheetData>
        <row r="2"><c r="A2" t="inlineStr"><is><t>Tag</t></is></c>
        <c r="C2" t="inlineStr"><is><t>Peak</t></is></c></row>
        <row r="3"><c r="C3" t="inlineStr"><is><t>kW</t></is></c>
        <c r="D3" t="inlineStr"><is><t>kVA</t></is></c></row>
        <row r="5"><c r="A5" t="inlineStr"><is><t>001</t></is></c>
        <c r="C5"><v>27.5</v></c><c r="D5"><f>C5/0.8</f><v>39</v></c></row>'''+tail+'''
        </sheetData><mergeCells><mergeCell ref="A2:A3"/><mergeCell ref="C2:D2"/></mergeCells></worksheet>''')


class Tables(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.book=Path(tmp.name)/'station.xlsx'
        self.csv=Path(tmp.name)/'station.csv'

    def test_sparse_merged(self):
        sample_book(self.book)
        rows=tw.records(self.book,{'ref':'Tag','p':'Peak / kW'},'Duty',header=(2,3),locations=True)
        self.assertEqual(rows,[dict(ref='001',p=27.5,_row=5)])
        self.assertEqual(tw.read_xlsx(self.book)['Duty'][4][3],39)
        for kw in [dict(sheet='No'),dict(header=2),dict(header=(1,3),sheet='missing')]:
            with self.assertRaises(ValueError):tw.records(self.book,['Tag'],**kw)
        with self.assertRaisesRegex(ValueError,'formulas'):
            tw.records(self.book,['Peak / kVA'],header=(2,3))

    def test_malformed_location(self):
        for extra in ('<row r="5"/>','<row r="7"><c r="A6"/></row>',
                      '<row r="6"><c r="B6"/><c r="B6"/></row>'):
            sample_book(self.book,extra)
            with self.assertRaises(ValueError):tw.read_xlsx(self.book)

    def test_source_rows(self):
        self.csv.write_text('Duty ledger\nID;Rate [L/s];Source\n\nR-01;5;"B; C"\n',encoding='utf-8-sig')
        values=tw.records(self.csv,{'tag':'ID','q':['Q L/s','Rate [L/s]']},delimiter=';',locations=True)
        self.assertEqual(values,[dict(tag='R-01',q='5',_row=4)])
        with self.assertRaises(ValueError):tw.records(self.csv,['Rate [L/min]'],delimiter=';')

    def test_ambiguity(self):
        for table in ('ID,x,x\nb,1,2\n','ID,x\nID,x\nA,1\n','x,ID\nA,2\nx,ID\n'):
            self.csv.write_text(table,encoding='utf-8')
            with self.assertRaises(ValueError):tw.records(self.csv,['ID','x'])
        with self.assertRaises(ValueError):tw.records(self.csv,['ID','x'],header=1)
        self.csv.write_text('kW,MW\n1,2\n',encoding='utf-8')
        with self.assertRaises(ValueError):tw.records(self.csv,{'P':['kW','MW']})

    def test_join(self):
        rows=[dict(tag='01',n=1),dict(tag='01',n=2)]
        self.assertEqual(tw.index_unique(rows,'tag','n')['01',2],rows[-1])
        with self.assertRaises(ValueError):tw.index_unique(rows,'tag')
        for v in [None,'',' 01',True,float('nan')]:
            with self.assertRaises(ValueError):tw.index_unique([{'tag':v}],'tag')

    def test_csv_errors(self):
        for value in ('a,a\nX,1','a,\nX,1','a,b\nX,1,2','a,b\nX'):
            self.csv.write_text(value,encoding='utf-8')
            with self.assertRaises(ValueError):tw.read_csv(self.csv)
        self.csv.write_text('a,b\nX,1\n',encoding='utf-8-sig')
        self.assertEqual(tw.read_csv(self.csv),[dict(a='X',b='1')])
