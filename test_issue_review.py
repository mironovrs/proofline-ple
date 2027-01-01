import unittest

from issue_review import decisions, same_register


class Release(unittest.TestCase):
    def setUp(self):
        self.adopt=['CONFLICT 1: ADOPTED DR-7 B | SET ASIDE DR-7 A']
        self.text=self.adopt[0]+'\nGOVERNING CONSTRAINT L: area (relative margin 0.0001000)'
        self.limits={'L':{'area':.00010004,'power':.3}}
        self.rows=[dict(id=str(n),document='R',clause='3',requirement='gap',
                        value='7 ft',items_bound=x) for n,x in enumerate(('L','U'))]

    def test_complete(self):
        self.assertEqual(decisions(self.text,self.adopt,self.limits),1)
        self.assertEqual(same_register(list(reversed(self.rows)),self.rows),2)

    def test_document(self):
        for edit in (' B |','ADOPTED','margin','L:','0.0001','area','GOVERNING'):
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                decisions(self.text.replace(edit,'x'),self.adopt,self.limits)
        for edit in ('\n'+self.text,'\n'+self.text.splitlines()[1]):
            with self.assertRaises(ValueError):decisions(self.text+edit,self.adopt,self.limits)

    def test_consistent_but_not_governing(self):
        text=self.text.replace('area','power').replace('0.0001000','0.3000000')
        with self.assertRaises(ValueError):decisions(text,self.adopt,self.limits)
        self.limits['L']['power']=float('nan')
        with self.assertRaises(ValueError):decisions(self.text,self.adopt,self.limits)

    def test_register_drift(self):
        x,y=self.rows
        for wrong in ([],[x],[x,dict(y,id='0')],[x,dict(x,id='1')],
                      [x,dict(y,clause='6')],[x,dict(y,value='7 m')],
                      [x,dict(y,requirement=' ')],[x,dict(y,units='feet')]):
            with self.subTest(rows=wrong),self.assertRaises(ValueError):
                same_register(wrong,self.rows)
