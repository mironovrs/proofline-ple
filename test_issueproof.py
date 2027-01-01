"""A change must follow the drawing, even when every subtotal still matches."""
from types import SimpleNamespace as NS
import unittest
from issueproof import check_review,paths,witnesses,check_index


def project():
    sheets={}
    for tag in 'IABCD':
        sh=NS(no=tag,blocks={},added=False,rev='',size=1.5,prefix='P-',history=[],title='Panel '+tag)
        sheets[tag]=sh
        for key in ['one','two']:sh.blocks[key]=NS(refs=[])
    for src,id1,dst,id2 in [('A','one','B','two'),('B','two','C','one'),('C','one','A','one'),
                              ('B','one','D','two')]:
        sheets[dst].blocks[id2].refs.append((src,id1,'DETA'))
    c=NS(name='r4',sheet='A',view='one',kind='DELETION',optional=False,author='u4',reason='',
          significance='HIGH',add=False,impacted={'B','C'},tombstone=False)
    g=NS(sheets=sheets,all=sheets,comments=[c],order=list('IABCD'),index='I')
    row=dict(COMMENT_ID='r4',PRIMARY_SHEET='A',PRIMARY_VIEW='one',AUTHOR='u4',SIGNIFICANCE='HIGH',
        RESPONSE='CONCUR',CLOSURE='INCORPORATED',VALIDITY='VALID',VOID_REASON='',CHANGE_KIND='DELETION',
        RESOLUTION='Check affected views when removing the fixture.',SHEETS_CHANGED='A',SHEETS_IMPACTED='B;C')
    return g,row


class Links(unittest.TestCase):
    def test_graph(self):
        g,row=project()
        self.assertEqual(check_review(g,[row]),set('IABC'))
        self.assertEqual(witnesses(g,{'r4'})[0][1:],(2,'A/one → B/two → C/one'))
        for mutation in [dict(PRIMARY_VIEW='two'),dict(SHEETS_IMPACTED='B;D'),dict(SHEETS_IMPACTED='B;C;D'),
                         dict(RESPONSE='NON_CONCUR'),dict(CLOSURE='VOID'),dict(CHANGE_KIND='ADDITION'),
                         dict(SHEETS_CHANGED='B',SHEETS_IMPACTED='A;C'),dict(RESOLUTION='')]:
            with self.assertRaises(ValueError):check_review(g,[row|mutation])
        g.sheets['D'].blocks['two'].refs.append(('B','two','DETA'))
        with self.assertRaises(ValueError):witnesses(g,{'r4'})

    def test_files(self):
        g,row=project()
        active=check_review(g,[row])
        idx=[dict(SHEET_NUMBER=k,INDEX_ORDER=i,IN_THIS_ISSUE='YES' if k in active else 'NO',
                  ISSUE_ACTION='REPLACE' if k in active else 'UNCHANGED',SHEET_NAME=g.all[k].title,
                  CURRENT_REVISION='1' if k in active else '') for i,k in enumerate(g.order,1)]
        changes=[dict(SHEET_NUMBER=k,OVERFLOW_OPTION='NONE',MARK='1',ROW_POSITION='1') for k in sorted(active)]
        plans=[dict(SHEET_NUMBER=k,BUNDLE_FILE='14Amend0002dwg.pdf',BUNDLE_ID='1',PLOT_PDF_MB=1.5,
                    DISCIPLINE_DESIGNATOR='P-') for k in sorted(active)]
        listed=dict(n_bundles=1,issue_state='AMENDMENT',change_number='0002')
        test=lambda:check_index(g,idx,active,changes,plans,listed,'14',8)
        test()
        for item,field,val in [(plans[1],'PLOT_PDF_MB','1.4'),(plans[0],'BUNDLE_FILE','alt.pdf'),
                               (idx[2],'CURRENT_REVISION','3'),(changes[0],'ROW_POSITION','2')]:
            old=item[field]
            item[field]=val
            with self.assertRaises(ValueError):test()
            item[field]=old
