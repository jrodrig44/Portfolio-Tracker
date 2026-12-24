"""Run regression discovery with production SQLite paths redirected to fixtures.

The guard applies before application imports and forbids real HTTP provider calls.
Mocked transports still work. Temporary tests keep their normal database paths.
"""
from pathlib import Path
from contextlib import closing
import os
import sqlite3
import sys
import tempfile
import unittest


def main():
    """Own disposable default databases for older tests with implicit paths."""
    root=Path(__file__).resolve().parents[1]
    os.environ['PORTFOLIO_TRACKER_SKIP_DOTENV']='1'
    sys.path.insert(0,str(root))
    with tempfile.TemporaryDirectory(prefix='pt-regression-') as folder:
        temporary=Path(folder)
        from tests.manual_closed_positions import seed
        seed(temporary/'portfolio.db',temporary/'stash_statement_history.sqlite')
        connect=sqlite3.connect
        def isolated_connect(database,*args,**kwargs):
            value=str(database)
            if value!=':memory:':
                raw=value.removeprefix('file:').split('?',1)[0]
                path=Path(raw).resolve()
                if (root/'data').resolve() in path.parents:
                    destination=temporary/path.name
                    value=str(destination) if not value.startswith('file:') else destination.as_uri()+('?' + value.split('?',1)[1] if '?' in value else '')
            return connect(value,*args,**kwargs)
        sqlite3.connect=isolated_connect
        import dotenv
        original_dotenv=dotenv.load_dotenv
        def isolated_dotenv(dotenv_path=None,*args,**kwargs):
            if dotenv_path is None or Path(dotenv_path).resolve()==root/'.env': return False
            return original_dotenv(dotenv_path,*args,**kwargs)
        dotenv.load_dotenv=isolated_dotenv
        os.environ.pop('ONEMIN_AI_API_KEY',None)
        # New public retrieval has its own transport, separate from httpx/AI.
        # Default activation is disabled and accidental real sockets fail closed.
        os.environ['PORTFOLIO_PUBLIC_RESEARCH_ENABLED']='false'
        os.environ['PORTFOLIO_RESEARCH_ADJUSTMENTS_ENABLED']='false'
        # Block at the socket layer, not by replacing httpx.get/post: the live-acceptance guard tests deliberately mock
        # httpx.Client.send *below* the guard, and a function-level stub would pre-empt that path so nothing was sent.
        # Every non-loopback connection or name lookup fails closed here, whichever HTTP library asks for it.
        import socket
        loopback={'localhost','127.0.0.1','::1'}
        real_connect,real_getaddrinfo=socket.socket.connect,socket.getaddrinfo
        def blocked(*a,**kw):raise AssertionError('Live HTTP requests forbidden in regression suite')
        def offline_dns(host,*a,**kw):
            if isinstance(host,bytes):host=host.decode()
            if host is not None and host not in loopback:raise PermissionError('Regression runner blocks external DNS')
            return real_getaddrinfo(host,*a,**kw)
        def offline_connect(self,address):
            if isinstance(address,tuple) and address and address[0] not in loopback:raise PermissionError('Regression runner blocks external sockets')
            return real_connect(self,address)
        socket.getaddrinfo=offline_dns
        socket.socket.connect=offline_connect
        import research_retrieval
        research_retrieval._PinnedHTTPS.connect=blocked
        suite=unittest.defaultTestLoader.discover(str(root/'tests'),pattern=os.environ.get('PORTFOLIO_REGRESSION_PATTERN','test*.py'))
        result=unittest.TextTestRunner(verbosity=1).run(suite)
        return 0 if result.wasSuccessful() else 1


if __name__=='__main__':sys.exit(main())
