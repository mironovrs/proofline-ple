from unittest import TestCase
import numpy as np
from membrane import Line,Mesh
import virtual_work as vw


class Energy(TestCase):
    def test_corner_modes(self):
        a,b,t,forces=vw.local(8,10,5,[0,0,1,1],[0.,0.,0.,0.])
        self.assertEqual((a,b,t),(0,5,5))
        self.assertEqual(list(forces),[(-2.5,-2.5),(-2.5,2.5),(2.5,2.5),(2.5,-2.5)])
        a,b,t,forces=vw.local(8,10,5,[1,-1,1,-1],[0.,0.,0.,0.])
        self.assertAlmostEqual(a+b,13*16/12)
        self.assertEqual(t,0)
        a,b,t,forces=vw.local(8,10,5,[0,0,-1,-1],[0.,1.,1.,0.])
        self.assertEqual((a,b,t),(0,0,0))

    def test_gradient(self):
        rng=np.random.default_rng(411)
        x,y=rng.normal(size=(2,4,9))
        x0,y0=rng.normal(size=(2,4,9))
        p,q,r,forces=vw.local(10,23,4,x,y)
        d=sum(f*dx+g*dy for (f,g),dx,dy in zip(forces,x0,y0))
        def twice(s):
            a,b,*_=vw.local(10,23,4,x+s*x0,y+s*y0)
            return a+b
        np.testing.assert_allclose(d,(twice(1)-twice(-1))/4,rtol=1.e-12,atol=1.e-11)

    def test_global_pass_local_miss(self):
        m=Mesh(5.,3.,1.,lambda x,y:x>2.)
        bars={'a':Line((0,0),(5,0)),'b':Line((0,3),(0,0))}
        springs=[('a',0,10,0),('b',1,20,0),('c',1,12,5),('d',1,4,0)]
        m.prepare(1280,2220,bars,springs)
        load=np.random.default_rng(5486).normal(size=(m.n,2))
        g=[201,234]
        ea=[9000,15500]
        z=m.solve(g,ea,load,verify=True)
        def verify(f):return vw.verify(m,z,f,1280,2220,g,ea,[s[2] for s in springs])
        report=verify(load)
        self.assertAlmostEqual(sum(report.shares),1.)
        self.assertEqual((report.dofs,report.cases),(m.n,2))
        moved=load.copy()
        moved[0,0]+=1
        moved[2,0]-=1
        m.balance(z.u,moved)
        with self.assertRaisesRegex(ValueError,'nodal'):verify(moved)
        for key in ('axial','stress','restoring'):
            col=getattr(z,key)
            first=col[0,0]
            col[0,0]=first+0.001
            with self.assertRaisesRegex(ValueError,'recovery mismatch'):verify(load)
            col[0,0]=first
        load[0,0]=np.nan
        with self.assertRaisesRegex(ValueError,'nonfinite'):verify(load)
