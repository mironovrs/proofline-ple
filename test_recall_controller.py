"""Two compaction paths using the actual streaming message representation."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock


class Context(unittest.IsolatedAsyncioTestCase):
    def make(self,count=3,width=720):
        import engine
        from harness import Proofline
        session=SimpleNamespace(log=AsyncMock(),time_left=lambda:2400)
        agent=Proofline(session)
        agent.messages=[{'role':'system','content':'Answer from records.'},
                        {'role':'user','content':'Read the available design notes.'}]
        for i in range(count):
            turn=engine.Reply()
            name='bash' if i==1 else 'read_file'
            call=f'probe{i}'
            turn.calls[i]=dict(id=call,name=name,extra={},function_extra={},arguments='{}')
            agent.messages.append(turn.message())
            body='Issued notes\n'+'e'*width+f'\nHX-{i} nominal capacity {50+i} kW'
            agent.messages.append(dict(role='tool',tool_call_id=call,content=body))
        notes=engine.Reply()
        notes.finish='stop'
        notes.text='Several specifications have been consulted.'
        agent.stream=AsyncMock(return_value=notes)
        return agent

    async def test_force_cut_without_call(self):
        agent=self.make()
        self.assertTrue(await agent.compact(force=True))
        agent.stream.assert_not_awaited()
        self.assertEqual(len(agent.readings_cache.records),1)
        self.assertIn('past_readings_for_recall',agent.messages[-1]['content'])
        self.assertIn('HX-2 nominal capacity 52',agent.messages[-1]['content'])
        self.assertNotIn('HX-0 nominal',agent.messages[3]['content'])
        out=await agent.perform_tool('recall_reading',{'query':'HX-0','record':'H1'})
        self.assertIn('50 kW',out)
        self.assertIn('possibly stale',out)
        self.assertNotIn('51 kW',await agent.perform_tool('recall_reading',{'query':'HX-1'}))
        self.assertNotIn('52 kW',await agent.perform_tool('recall_reading',{'query':'HX-2'}))
        self.assertFalse(await agent.compact(force=True))
        self.assertEqual(len(agent.readings_cache.records),1)

    async def test_notes_preserve_only_past_evidence(self):
        agent=self.make(count=10,width=180)
        self.assertTrue(await agent.compact())
        agent.stream.assert_awaited_once()
        self.assertEqual(len(agent.readings_cache.records),6)
        self.assertIn('Several specifications',agent.messages[2]['content'])
        self.assertIn('56 kW',agent.readings_cache.search('HX-6'))
        self.assertNotIn('57 kW',agent.readings_cache.search('HX-7'))
        self.assertNotIn('51 kW',agent.readings_cache.search('HX-1'))
        self.assertNotIn('56 kW',self.make().readings_cache.search('HX-6'))
