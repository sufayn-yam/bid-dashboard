import ssl, unittest, sys, types, tempfile, json
from pathlib import Path
from datetime import date
from unittest.mock import patch, MagicMock
from bid_search import tls, sam_api, usaspending_api as usa

class TLSContextTests(unittest.TestCase):
    def test_windows_native_context(self):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        factory=MagicMock(return_value=context)
        with patch.object(tls.sys,'platform','win32'), patch.dict(sys.modules,{'truststore':types.SimpleNamespace(SSLContext=factory)}):
            handler=tls.secure_https_handler()
        factory.assert_called_once_with(ssl.PROTOCOL_TLS_CLIENT)
        self.assertIs(handler._context,context)
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_default_context(self):
        with patch.object(tls.sys,'platform','linux'):
            context=tls.secure_https_handler()._context
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_both_clients_use_handler(self):
        handler=tls.secure_https_handler()
        with tempfile.TemporaryDirectory() as d:
            for module in (usa,sam_api):
                response=MagicMock(); response.read.return_value=json.dumps({'results':[],'page_metadata':{}}).encode(); response.headers={}
                opener=MagicMock(); opener.open.return_value.__enter__.return_value=response
                with patch.object(module,'secure_https_handler',return_value=handler) as factory, patch.object(module.urllib.request,'build_opener',return_value=opener) as build:
                    if module is usa:
                        usa.lookup('pump',usa.MODES[0],date(2025,1,1),date(2025,12,31),confirmed=True,path=Path(d)/'usa.db')
                    else:
                        sam_api.lookup('Opportunities',{'title':'pump'},confirmed=True,path=Path(d)/'sam.db',config=(True,'fake-key',5))
                    factory.assert_called_once(); self.assertIs(build.call_args.args[1],handler); opener.open.assert_called_once()
