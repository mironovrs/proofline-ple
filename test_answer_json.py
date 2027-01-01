from unittest import TestCase
from answer_json import object_only


class Answer(TestCase):
    def test_exact(self):
        for text in ['{"id":"c"}','```json\n{"id":"c"}\n```',' \r\n```JSON \r\n{"id":"c"}\r\n```\n']:
            self.assertEqual(object_only(text,['id']),dict(id='c'))

    def test_uncertain(self):
        for text in ['{"id":2} {"id":3}','{"id":2,"id":2}','{"id":{"x":1,"x":1}}',
                     'Answer {"id":2}', '[]', '{"id":3,"why":4}','{"id":NaN}',
                     '```python\n{"id":"c"}\n```','```json\n{"id":1}\n``` or {"id":2}']:
            with self.assertRaises(ValueError):object_only(text,['id'])
