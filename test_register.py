import io
import unittest
from recordguard import original_table


class IssuedRows(unittest.TestCase):
    def setUp(self):
        self.header=('document','clause','value','items')
        self.rows=[('Doc 08','2.1','018','north'),('Doc 08','2.1',2.4,'east')]

    def test_keep_both_references(self):
        self.assertEqual(original_table('Register',self.header,self.rows,[self.header,*self.rows]),2)
        for actual in [self.rows[1:],self.rows[:1],[self.rows[0]]*2,self.rows*2,self.rows[::-1],
                       [('Doc 08','2.1',18,'north'),self.rows[1]],
                       [self.rows[0],('Doc 08','2.1','2.4','east')]]:
            with self.assertRaises(ValueError):
                original_table('Register',self.header,self.rows,iter([self.header,*actual]))

    def test_header_and_blanks(self):
        with self.assertRaises(ValueError):
            original_table('Register',self.header,self.rows,[self.header[::-1],*self.rows])
        same=[self.header,*self.rows,(None,)*4]
        self.assertEqual(original_table('Register',self.header,self.rows,same),2)
        self.assertEqual(original_table('Reg',['a'],[['']],iter([['a'],[None]])),1)

    def test_against_reader(self):
        import openpyxl
        import exports
        book=openpyxl.Workbook()
        sheet=book.active
        sheet.title='Register'
        sheet.append(self.header)
        def save():
            b=io.BytesIO()
            book.save(b)
            return b.getvalue()
        original=save()
        x=exports.schedule(original,{'Register':self.rows})
        fresh=openpyxl.load_workbook(io.BytesIO(x))
        self.assertEqual(list(fresh.active.values)[1:],self.rows)
        fresh.close()
        sheet.cell(8,3,259)
        with self.assertRaisesRegex(ValueError,'extra rows'):
            exports.schedule(save(),{'Register':self.rows})
        # A long spreadsheet string is silently limited by the storage format.
        with self.assertRaises(ValueError):
            exports.schedule(original,{'Register':[('A','2','Z'*34000,'B')]})
        book.close()
