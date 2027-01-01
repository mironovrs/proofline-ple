"""Audit row and file identity independently from the design calculation."""
import unittest
from fractions import Fraction
from column_pair import compare,limits,columns,read
from document_status import current_revisions


class ActiveEdition(unittest.TestCase):
    def example(self,extra=''):
        return ('1 Current revisions transmitted\n'
                'PL-07 Pipe supports and\nhangers Rev 2 Mechanical\n'
                'R-40 Thermal load report\nAppendix\nRevision A2 Mechanical\n'
                'LS-8 Slab plan Rev H Structural. Supersedes Rev G\n'+extra+
                '2 Superseded records\nPL-07 Obsolete Rev 17\n')

    def test_continuations(self):
        self.assertEqual(current_revisions(self.example()),
                         {'PL-07':'2','R-40':'A2','LS-8':'H'})
        self.assertNotIn('FX-04',current_revisions(self.example(
            'FX-04 Record only\nWF-1 Wall profile Rev 2\n')))

    def test_refusals(self):
        for s in (self.example('PL-07 Duplicate Rev 3\n'),
                  self.example().split('2 Superseded')[0], self.example()*2):
            with self.assertRaises(ValueError):current_revisions(s)


class Units(unittest.TestCase):
    def chart(self,variant='clean',scale=1,reverse=False):
        from reportlab.pdfgen.canvas import Canvas
        import io
        buf=io.BytesIO()
        doc=Canvas(buf,pagesize=(640,800),invariant=True)
        doc.translate(12,40)
        doc.scale(scale,scale)
        doc.setFont('Helvetica',10)
        numbers=[('(in)','1.00','2.50'),('(mm)','25.4','63.5')]
        if variant=='conflict':numbers[1]=('(mm)','26.0','63.5')
        if variant=='truncated':numbers[1]=('(mm)','25.4*','63.5')
        if variant=='missing':numbers[1]=('(mm)','','63.5')
        if variant=='duplicate unit':numbers[1]=('(in)','25.4','63.5')
        if reverse:numbers.reverse()
        for i,(tag,a,b) in enumerate(numbers):
            x=215+i*96
            doc.drawCentredString(x,488,tag)
            doc.drawCentredString(x,408,b)
            doc.drawCentredString(x,428,a)
        doc.drawString(25,510,'Service opening')
        doc.drawString(25,428,'Supply pipe')
        doc.drawString(25,408,'Return pipe' if variant!='duplicate row' else 'Supply pipe')
        doc.showPage()
        doc.save()
        return buf.getvalue()

    def test_paint_order(self):
        for scale in (.65,1,1.36):
            for reverse in (True,False):
                pdf=self.chart(scale=scale,reverse=reverse)
                self.assertEqual(read(pdf,'Supply pipe','in','mm','Service','opening'),(1,'1.00','25.4'))
                self.assertEqual(read(pdf,'Return pipe','mm','in','','',1),(1,'63.5','2.50'))

    def test_corrupted_cells(self):
        for fault in ('missing','conflict','truncated','duplicate unit','duplicate row'):
            with self.assertRaises(ValueError):read(self.chart(fault),'Supply pipe','mm','in','','',1)
        with self.assertRaises(ValueError):read(self.chart(),'Supply pipe','mm','in','','',2)

    def test_ranges(self):
        self.assertEqual(limits('1,250.0'),(Fraction(24999,20),Fraction(25001,20)))
        self.assertTrue(compare('29.0','psf','1.39','kPa'))
        self.assertTrue(compare('400','mm','0.4','m'))
        for missing in ('','0 0','0.','---','5e3','1,0','NaN','7 note'):
            with self.assertRaises(ValueError):limits(missing)
        for args in (('29.0','psf','1.36','kPa'),('400','mm','0.4','s')):
            with self.assertRaises(ValueError):compare(*args)

    def test_window(self):
        a,b=columns((16,42,10),(120,97,9),(56,97,9))
        self.assertLess(b[2],a[0])
        for x,y,z in (((16,42,10),(120,97,9),(126,97,9)),
                      ((16,42,10),(120,92,9),(56,98,9)),
                      ((16,49,10),(112,50,9),(56,50,9))):
            with self.assertRaises(ValueError):columns(x,y,z)
