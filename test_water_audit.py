"""Invented water circuits, distinct from all supplied projects."""
from copy import deepcopy
import unittest

from commission import matrix
from water_audit import check_additions, check_points, drain_label


class Checks(unittest.TestCase):
    def test_calendar_and_portable_storage(self):
        from water_audit import water_windows
        used=[dict(start_h=18,finish_h=30,water_draw_gal=120)]
        self.assertEqual(water_windows(used,{0:60,1:60}),(60,0,120,6))
        with self.assertRaises(ValueError):
            water_windows(used,{0:75,1:45})

    def setUp(self):
        self.c = dict(doc='Manual A',cond_max=321,ph_window=(7,8),silica_film=(15,20,7,9,5,8),
                      azole_film=(3,6,6,8,4,9),silica=(25,40),azole=3,bacteria=100,
                      service=(7,9),service_limit=8.5,polymer=2,density=8.)
        self.l = dict(manhole='MH-6',ph_range=(6,9),temp=114,solids=60,metals={'nickel':1})
        self.g = {'X':dict(drain='T.4-A/5',copper=True,aluminium=True,system=2500.)}
        self.p = {}
        self.r = []
        def add(stage,role,q,target,**extra):
            self.p[role] = dict(role=role,density=4.,fraction=25,unit='gal',species=role,**extra)
            self.r.append(dict(product_id=role,stage=stage,circuit_id='X',basis_volume_gal=2500,
                               product_quantity=q,product_unit='gal',target_ppm=target,
                               active_species=role,ph_target_lo=7,ph_target_hi=8,hold_days=6))
        add('CHEM_CLEAN','cleaner',7.5,'',application='3 gal for 1,000 gal')
        add('CHEM_CLEAN','dispersant',.04,2)
        add('PASSIVATE','inhibitor',.32,16)
        add('PASSIVATE','azole',.06,3)
        add('FINAL_FILL','inhibitor',.28,30)
        add('FINAL_FILL','azole',0,3)

    def test_device_delimiters(self):
        for end in [', 8 in outlet', '  coupling', ')', '\n','']:
            self.assertEqual(drain_label('FIELD DRAIN: T.4-A/5'+end),'T.4-A/5')
        for s in ['DRAIN\n20G','DRAIN A-1, DRAIN A-2','DRAIN A-1#?']:
            with self.assertRaises(ValueError):
                drain_label(s)

    def test_stations_and_bounds(self):
        rows = matrix('X',self.g['X'],self.c,self.l)
        check_points(rows,self.g,self.c,self.l)
        germs = next(r for r in rows if r['units']=='CFU/mL')
        for row,k,v in [(rows[0],'sample_point_tag','T.4-A/5,'),
                         (rows[1],'threshold_value',8),(germs,'threshold_op','<='),
                         (germs,'method','accept equality')]:
            edited = deepcopy(rows)
            edited[rows.index(row)][k] = v
            with self.assertRaises(ValueError):
                check_points(edited,self.g,self.c,self.l)
        with self.assertRaises(ValueError):
            check_points(rows[:-1],self.g,self.c,self.l)

    def test_mass_reconstruction(self):
        check_additions(reversed(self.r),self.g,self.p,self.c)
        for i,k,v in [(4,'product_quantity',.6),(5,'target_ppm',0),(0,'target_ppm',1),
                      (1,'active_species','wrong'), (2,'hold_days',3),(3,'ph_target_hi',9),
                      (0,'basis_volume_gal',2499), (0,'product_quantity',7.6),
                      (5,'product_quantity',float('nan'))]:
            edited = deepcopy(self.r)
            edited[i][k] = v
            with self.assertRaises(ValueError):
                check_additions(edited,self.g,self.p,self.c)
        with self.assertRaises(ValueError):
            check_additions(self.r[:-1],self.g,self.p,self.c)
