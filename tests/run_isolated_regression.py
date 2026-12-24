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
        import httpx
        def blocked(*a,**kw):raise AssertionError('Live HTTP requests forbidden in regression suite')
        httpx.post=blocked
        httpx.get=blocked
        import research_retrieval
        research_retrieval._PinnedHTTPS.connect=blocked
        suite=unittest.defaultTestLoader.discover(str(root/'tests'))
        result=unittest.TextTestRunner(verbosity=1).run(suite)
        return 0 if result.wasSuccessful() else 1


if __name__=='__main__':sys.exit(main())
