"""Deterministic controls for the optional time and evidence reminders."""
import unittest
import pace


class Reminders(unittest.TestCase):
    def test_exact_cycles_and_breaks(self):
        for period in range(1,5):
            m=pace.Monitor()
            for step in range(period*3):
                ans=m.observe('read_file',{'path':str(step%period)},'record')
                self.assertEqual(ans,period if step==3*period-1 else 0)
            for _ in range(7):
                self.assertEqual(m.observe('read_file',{'path':'a'},'record'),0)
        m=pace.Monitor()
        for i in range(30):
            self.assertFalse(m.observe('read_file',{'path':str(i%5)},'record'))

    def test_change_disarms(self):
        m=pace.Monitor()
        for i in range(100):
            for _ in range(2):
                self.assertEqual(m.observe('read_file',{'path':'a'},str(i)),0)
        for name,result in [('bash','exit code 0\nok'),('mcp_call','error: try again'),
                            ('edit_file','ok'),('workbench','Reopened project'),
                            ('bash','exit code 1 (timed out)\n'),('build_package','saved')]:
            for _ in range(15):self.assertFalse(m.observe(name,{},result))
        m=pace.Monitor()
        for _ in range(10):
            for name in ['read_file','read_file','bash']:
                self.assertFalse(m.observe(name,{},'record'))

    def test_failures_identical_in_spite_of_key_order(self):
        m=pace.Monitor()
        a={'path':'a','offset':0}
        b={'offset':0,'path':'a'}
        x=[m.observe('workbench',p,'Workbench error. Unknown column') for p in (a,b,a)]
        self.assertEqual(x,[0,0,1])
        for _ in range(120):m.observe('bash',{'command':'a'},'exit code 2\nfile missing')
        self.assertEqual(m.signalled,3)

    def test_timing_and_unknown_clock(self):
        self.assertEqual(pace.fraction(5,100,0,100,55,10),.5)
        self.assertEqual(pace.fraction(0,100,0,100,0,10),1.)
        self.assertEqual(pace.fraction(2,100,240,None,None,30),.5)
        self.assertEqual(pace.fraction(55,100,1,float('inf'),0,10),.55)
        self.assertEqual(pace.fraction(40,100,1,1,2,20),.4)

    def test_compaction_replaces_only_a_recorded_suffix(self):
        src='value\nProofline state\nsource note'
        a='\nProofline state\nA'
        b='\nProofline state\nB'
        self.assertEqual(pace.with_state(src,None,a),src+a)
        self.assertEqual(pace.with_state(src+a,a,b),src+b)
        self.assertEqual(pace.with_state(src+a+'more',a,b),src+a+'more'+b)


if __name__=='__main__':unittest.main()
