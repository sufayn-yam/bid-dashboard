"""Request-local TLS configuration; never weaken certificate verification."""
import ssl
import sys
import urllib.request


def secure_https_handler():
    if sys.platform == 'win32':
        try:
            import truststore
        except ImportError:
            raise RuntimeError('Install truststore in the shared virtual environment.') from None
        context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    else:
        context = ssl.create_default_context()
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    return urllib.request.HTTPSHandler(context=context)
