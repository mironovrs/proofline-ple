import csv
import io
from pathlib import Path
import unittest
from unittest.mock import patch

from commissions import TASKS,commission
import controller_report as report
from commissions_check import assess,expected
from test_commissions import bundle


def controls(directory,overrides=None):
    actor=directory[-1]
    out=io.StringIO()
    w=None
    for i,(_,family,*_) in enumerate(TASKS):
        for v in (0,1):
            job=commission(i,v)
            simulated=(i+v)%2==0 if directory.startswith('r') else v==1
            payload=bundle(job,job.reference,expected(job)) if simulated else None
            score=assess(job,payload)
            row={k:0 for k in report.METRICS}
            row.update(actor=report.ACTORS[actor],job=job.name,family=family,image='fixture',seconds=.25,
                       split_files=v,tokens=50,turns=1,calls=1,prompt=25,cached=15,output=25,exception='',
                       **score)
            if i==0 and v==0 and overrides:row.update(overrides)
            if not w:
                w=csv.DictWriter(out,fieldnames=row.keys())
                w.writeheader()
            w.writerow(row)
    out.seek(0)
    return out


class Report(unittest.TestCase):
    def test_matched_losses(self):
        def fake(path,*args,**kwargs):return controls(path.parent.name)
        with patch.object(Path,'open',fake):
            data=report.summary(Path('.'),False)
        for r in data['transfer_pairs']:
            if r['format']=='all':
                self.assertEqual((r['gained'],r['lost'],r['change']),(4,4,0))
        self.assertEqual(len(data['transfer_sample']),32)
        self.assertEqual(len(data['transfer_families']),8)
        self.assertTrue(all(r['mean_difference']==0 for r in data['transfer_influence']))

    def test_reject_dropped_or_inconsistent(self):
        for change in [{'job':'unrelated'},{'pass':0},{'cached':40},{'matched_cells':0},{'split_files':1}]:
            with patch.object(Path,'open',return_value=controls('rM',change)):
                with self.assertRaises(ValueError):report.audit(Path('rM'),'M')
