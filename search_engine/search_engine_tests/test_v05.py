import unittest,tempfile,socket,ssl,urllib.error,json
from pathlib import Path
from datetime import date
from bid_search import usaspending_api as usa
class DiagnosticsTests(unittest.TestCase):
    def test_diagnostics(self):
        cases=[(TimeoutError(),'timed out'),(urllib.error.URLError(socket.gaierror()),'DNS'),(urllib.error.URLError(ssl.SSLError()),'TLS'),(json.JSONDecodeError('bad','',0),'non-JSON'),(urllib.error.HTTPError(usa.URL,503,'unavailable',{},None),'HTTP 503')]
        with tempfile.TemporaryDirectory() as d:
            for i,(err,expected) in enumerate(cases):
                calls=[]
                def fail(body):calls.append(body);raise err
                with self.assertRaisesRegex(ValueError,expected):usa.lookup('pump',usa.MODES[0],date(2025,1,1),date(2025,12,31),confirmed=True,path=Path(d)/f'{i}.db',transport=fail)
                self.assertEqual(len(calls),1)
            with self.assertRaisesRegex(ValueError,'Unexpected response schema'):
                usa.lookup('pump',usa.MODES[0],date(2025,1,1),date(2025,12,31),confirmed=True,path=Path(d)/'schema.db',transport=lambda _: {'error':'bad'})
