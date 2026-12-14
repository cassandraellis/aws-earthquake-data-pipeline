import os
import sys
import unittest
from unittest.mock import Mock, patch
import relay
from pipeline import rows


class Delivery(unittest.TestCase):
    @patch.dict(os.environ, LAKE="test")
    def test_retry(self):
        sdk = Mock()
        store = sdk.client.return_value
        store.put_object.side_effect = [TimeoutError, None]
        batch = [list(map(str,row)) for row in rows()]
        with patch.dict(sys.modules, boto3=sdk), patch.object(relay,"invoke",side_effect=[batch,batch,None]) as call:
            with self.assertRaises(TimeoutError):
                relay.handler({},None)
            self.assertEqual(call.call_count,1)
            result = relay.handler({},None)
            self.assertEqual(result["count"],20)
            self.assertEqual(store.put_object.call_args_list[0],store.put_object.call_args_list[1])
            call.assert_called_with(store,action="ack",keys=[r[0] for r in batch])

    def test_empty(self):
        sdk = Mock()
        with patch.dict(sys.modules,boto3=sdk), patch.object(relay,"invoke",return_value=[]):
            self.assertEqual(relay.handler({},None),{"count":0})
            sdk.client.return_value.put_object.assert_not_called()
