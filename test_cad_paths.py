"""Independent analytic drawings. The block base is part of the transform."""
import math
import unittest
import cad_paths as paths


class Curves(unittest.TestCase):
    def test_tilted(self):
        for flag in [-1,1]:
            n=paths.bulged([(0,0,flag),(0,10,0)],False,(0,3,0),(0,0,3))
            self.assertAlmostEqual(n,15*math.pi)
        self.assertAlmostEqual(paths.sweep_angle(math.radians(350),math.radians(20)),math.pi/6)

    def test_ellipse(self):
        from scipy.special import ellipe
        n=paths.bulged([(0,0,-1),(10,0,-1)],True,(2,0),(0,3))
        self.assertAlmostEqual(n,60*ellipe(1.-4./9.))
        with self.assertRaises(ValueError):paths.arc_scale((1,1),(3,3),0,1)

    def test_tiny(self):
        x=paths.bulged([(0,0,-.00000001),(3,4,0)],False,(-2,1),(1,3))
        self.assertAlmostEqual(x,math.hypot(-2,15))


class CAD(unittest.TestCase):
    def test_block_array(self):
        import json
        import ezdxf
        doc=ezdxf.new('R2010')
        doc.units=2
        doc.layers.add('duct')
        child=doc.blocks.new('spool',base_point=(1,3))
        child.add_line((1,3),(4,7))
        child.add_text('AX-27',dxfattribs={'insert':(1,3,0)})
        parent=doc.blocks.new('pair')
        parent.add_blockref('spool',(20,1),dxfattribs={'rotation':90})
        block=doc.modelspace().add_blockref('pair',(7,0),dxfattribs={'xscale':-2,'yscale':3,'layer':'duct'})
        block.grid(size=(2,3),spacing=(50,80))
        result=paths.inventory(doc)
        self.assertEqual(result.units,2)
        self.assertFalse(result.skipped)
        self.assertEqual(result.counts['duct','LINE'],6)
        self.assertAlmostEqual(result.total['duct'],6*math.hypot(8,9))
        record=json.loads(paths.schedule(result,'takeoff duct'))
        self.assertEqual(record['unit'],'ft')
        self.assertEqual(record['inserts'],[['duct','pair',6]])
        self.assertEqual(len(result.instances),12)
        self.assertEqual(len(result.anchors),6)
        self.assertEqual(result.anchors[0][:3],['duct','AX-27',2])
        self.assertAlmostEqual(math.dist(result.anchors[0][3],result.instances[1][3]),0)
        self.assertFalse(record['cropped'])
        self.assertEqual(record['lengths'][0][2],{'LINE':6})

    def test_curve_types(self):
        import ezdxf
        doc=ezdxf.new('R2010')
        m=doc.modelspace()
        m.add_arc((0,0),2,300,30)
        m.add_circle((0,5),1)
        m.add_lwpolyline([(1,0,1),(-1,0,0)],format='xyb')
        m.add_polyline2d([(0,0),(0,2)])
        m.add_ellipse((0,0),major_axis=(3,0,0),ratio=1.)
        doc.layers.add('retired')
        doc.layers.get('retired').off()
        m.add_line((0,0),(5,5),dxfattribs={'layer':'retired'})
        result=paths.inventory(doc)
        self.assertAlmostEqual(result.total['0'],10*math.pi+2)
        self.assertEqual(result.skipped['hidden entities'],1)
        self.assertNotIn('retired',result.total)

    def test_clipped_geometry(self):
        import ezdxf
        from ezdxf.xclip import XClip
        doc=ezdxf.new('R2010')
        child=doc.blocks.new('t')
        child.add_line((0,0),(3,0))
        part=doc.modelspace().add_blockref('t',(0,0))
        clip=XClip(part)
        clip.set_block_clipping_path([(0,0),(2,2)])
        clip.enable_clipping()
        survey=paths.inventory(doc)
        self.assertFalse(survey.total)
        self.assertEqual(survey.skipped['clipped block'],1)


if __name__=='__main__':unittest.main()
