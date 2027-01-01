from unittest import TestCase
import past_readings as old


def pair(name='inspect_record',key='k',line='TU-2 | rated flow 14.7 m3/h'):
    return [dict(role='assistant',tool_calls=[dict(id=key,function=dict(name=name))]),
            dict(role='tool',tool_call_id=key,content='Overview\n'+'•'*610+'\n'+line)]


class Cache(TestCase):
    def test_confirm_cut(self):
        cache=old.Readings()
        report=pair()+pair(key='next',line='TU-12 | backup 6.3 m3/h')
        items=list(old.observed(report,[report[-1]]))
        cache.retain(items,report)
        self.assertEqual(len(cache.records),0)
        report[1]['content']=report[1]['content'][:400]+'\n[... removed to save context ...]'
        cache.retain(items,report)
        self.assertIn('[H1] inspect_record',cache.search('TU-2'))
        self.assertIn('14.7 m3/h',cache.search('tu-2','H1'))
        self.assertNotIn('6.3',cache.search('backup'))
        self.assertNotIn('14.7',cache.search('TU-2','H2'))
        self.assertFalse(any(old.observed(report,[report[-1]])))

    def test_scope_and_expiry(self):
        cache=old.Readings(items=2)
        for k in ('TU-2','TU-12','TU-21'):
            cache.retain(list(old.observed(pair(line=k+' terminal'),[])),[])
        self.assertEqual(len(cache.records),2)
        self.assertNotIn('terminal',cache.search('TU-2'))
        self.assertIn('H2',cache.search('TU-12'))
        self.assertNotIn('terminal',cache.search('TU-.+'))
        self.assertNotIn('terminal',old.Readings().search('TU-12'))
        for tool in ('bash','write_file','mcp_call','send_email','recall_reading'):
            self.assertFalse(any(old.observed(pair(name=tool),[])))

    def test_clipping_and_duplicates(self):
        cache=old.Readings(capacity=12000)
        for _ in range(2):cache.retain(list(old.observed(pair(line='Q.30\n'*1000),[])),[])
        self.assertEqual(cache.number,1)
        self.assertLess(len(cache.search('Q.30','H1')),3300)
        self.assertEqual(cache.search('Q.30','H1').count('[H1]'),4)
        self.assertNotIn('[H1]',cache.search('Q'))
        cache.retain(list(old.observed(pair(line='password = placeholder'),[])),[])
        self.assertEqual(cache.number,1)
        self.assertRaises(ValueError,cache.search,'')
        self.assertRaises(ValueError,cache.search,'a','H0')
        self.assertRaises(ValueError,cache.search,'\nA')
