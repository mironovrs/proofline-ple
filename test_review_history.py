"""An escalated closure cannot be replaced by an unrelated new comment."""
import unittest
from types import SimpleNamespace
from review_history import resolve, audit_voids


def row(key='C-4', state='CLOSED', note='Elevated to the panel, not reopened.', day='2025-01-19'):
    return dict(CHECKLIST_ITEM='Prior review of '+key,REVIEW_PHASE='Intermediate',RESULT=state,NOTE=note,DATE=day)


class Hold(unittest.TestCase):
    def test_exact_reference(self):
        self.assertTrue(resolve('C-4',[row()]).held)
        self.assertIsNone(resolve('C-4',[row('C-40'),row('AC-4'),row('C-4-E')]))
        # Neither an earlier phase nor the word elevation alone is a persistent lock.
        self.assertIsNone(resolve('C-4',[row(note='Elevated to project lead for advice.')]))
        self.assertIsNone(resolve('C-4',[row(note='Not elevated and never reopened.')]))

    def test_explicit_reopening(self):
        release=row(state='OPEN',note='Formally re-opened for checking.',day='2025-01-25')
        silent=row(state='OPEN',note='New discipline comment.',day='2025-01-27')
        self.assertTrue(resolve('C-4',[row(),silent]).held)
        self.assertFalse(resolve('C-4',[release,row(),row(),silent]).held)
        with self.assertRaisesRegex(ValueError,'ambiguous checklist'):
            resolve('C-4',[row(),dict(release,DATE=row()['DATE'])])

    def test_preserve_grounds(self):
        group=SimpleNamespace(comments=[SimpleNamespace(name='C-4',reason='No current approval'),
                                        SimpleNamespace(name='C-5',reason='')])
        item=dict(comment_id='C-4',reason=group.comments[0].reason)
        audit_voids([group],[item])
        for bad in [[],[item,item],[dict(item,reason='Other')],[dict(item,comment_id='C-5')]]:
            with self.assertRaises(ValueError):
                audit_voids([group],bad)
