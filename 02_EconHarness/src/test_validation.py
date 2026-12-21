import json
import unittest
from unittest.mock import Mock
from completion import scope_review
from model import DeepSeek, ProtocolError, payload


class Validation(unittest.TestCase):
    def test_scope(self):
        code="x=df.groupby('id').ffill()\ny=x[x.year>=start]"
        lines=scope_review('按组前向填充',code)['lines']
        self.assertEqual([i for i,_ in lines],[1,2])
        self.assertIsNone(scope_review('输出表头',code))

    def test_history(self):
        ctx=dict(history=[dict(action='run_code',result=['ok'])],recent=['ok'])
        self.assertNotIn('result',json.loads(payload(ctx))['history'][0])
        self.assertIn('result',ctx['history'][0])
        ctx['recent']=['failure']
        self.assertIn('result',json.loads(payload(ctx))['history'][0])

    def test_truncated(self):
        agent=DeepSeek.__new__(DeepSeek)
        agent.actions=True
        agent.model='mock'
        agent.client=Mock()
        agent.usage=[]
        agent.chat=Mock(return_value=('{"action":"finish"}','length',None))
        with self.assertRaises(ProtocolError):
            agent({},30)
