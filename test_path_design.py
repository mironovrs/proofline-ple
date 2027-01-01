from unittest import TestCase
from types import SimpleNamespace
import path_design as design
from power_study import Path,topology


class Design(TestCase):
    def test_backup_cuts_the_source_path(self):
        parents={'U':None,'A':'U','L':'A','X':'U'}
        source={'A':'G'}
        catalog={'U':[(3,2),(1,8)],'A':[(1,1)],'L':[(2,3),(1,5)],
                 'X':[(1,1)],'G':[(4,1),(3,3)]}
        self.assertEqual(design.select(parents,source,catalog,5),{'U':0,'A':0,'L':1,'X':0,'G':0})
        # The source drops are never added to one another.
        with self.assertRaises(ValueError):
            design.select(parents,source,catalog,3)

    def test_shared_upgrade(self):
        parents={'a':'s','b':'s','s':None}
        sizes={'a':[(1,4),(2,2)],'b':[(1,4),(2,2)],'s':[(2,7),(4,4)]}
        selected=design.select(parents,{},sizes,5)
        self.assertEqual(selected,{'a':1,'b':1,'s':0})
        self.assertEqual(design.select(parents,{},sizes,6),{'a':1,'b':1,'s':1})

    def test_bad_topology_and_exact_boundary(self):
        self.assertEqual(design.select({'x':None,'y':'x'},{},{'x':[(.1,2)],'y':[(.2,3)]},.3),
                         {'x':0,'y':0})
        for links in [{'a':'b'},{'a':'b','b':'a'}]:
            with self.assertRaises(ValueError):
                design.levels(links)
        with self.assertRaises(ValueError):
            design.select({'a':None,'b':'a'},{'a':'x','b':'y'},{k:[(0,1)] for k in 'abxy'},2)

    def test_out_of_order_emergency_path(self):
        names=[('c','Secondary','Load'),('b','Switch','Secondary'),('a','Bus','Switch'),
               ('d','GEN-2','Switch'),('s','utility transformer secondary','Bus')]
        p=SimpleNamespace(life='Switch',
           lines={k:Path(k,u,v,480,10,'EMT',70,1,1,False,u=='GEN-2') for k,u,v in names})
        topology(p)
        self.assertEqual(p.order,['s','a','b','c'])
        self.assertEqual(p.backup,{'a':'d'})
        self.assertEqual({k for k,x in p.lines.items() if x.emergency},set('abcd'))
