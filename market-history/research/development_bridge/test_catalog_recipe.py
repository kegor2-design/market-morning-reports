import os
import subprocess
import unittest
from unittest.mock import patch, Mock
from pathlib import Path
from test_execution_catalog_reference import BASE, raw
from catalog_recipe import execute

class Recipe(unittest.TestCase):
    def test_scope(self):
        for value in ({'schemas':['eie']},{'schemas':['archive','public']},{'schemas':['public','archive'],'sql':'x'},None):
            with self.assertRaises(ValueError): execute(value)
    @patch('catalog_recipe.os.geteuid', return_value=0)
    def test_root(self, _):
        with self.assertRaises(ValueError): execute({'schemas':['public','archive']})
    @patch('catalog_recipe.os.geteuid', return_value=1000)
    @patch.object(Path,'read_bytes',return_value=b'not pinned')
    def test_tampered_sql(self, *_):
        with self.assertRaises(ValueError): execute({'schemas':['public','archive']})
    @patch('catalog_recipe.os.geteuid', return_value=1000)
    @patch('catalog_recipe.subprocess.run')
    def test_success(self, run, _):
        run.return_value=Mock(returncode=0,stdout=raw(BASE).encode())
        with patch.dict(os.environ,{'PGPORT':'5432','PGUSER':'other','PGHOST':'elsewhere','PGSERVICE':'x','PGPASSWORD':'fixture','GH_TOKEN':'fixture'},clear=True):
            r=execute({'schemas':['public','archive']})
        argv=run.call_args.args[0];kw=run.call_args.kwargs
        self.assertEqual(r['status'],'COMPLETED')
        self.assertEqual(r['validated_strategy_count'],0)
        self.assertEqual(argv[argv.index('-U')+1],'backtest_ro')
        self.assertEqual(argv[argv.index('-h')+1],'127.0.0.1')
        self.assertEqual(kw['env']['PGOPTIONS'],'-c default_transaction_read_only=on')
        self.assertNotIn('GH_TOKEN',kw['env']);self.assertNotIn('PGSERVICE',kw['env'])
        self.assertEqual(kw['timeout'],25)
    @patch('catalog_recipe.os.geteuid', return_value=1000)
    @patch('catalog_recipe.subprocess.run', side_effect=subprocess.TimeoutExpired('psql',25))
    def test_timeout(self, *_):
        with self.assertRaisesRegex(RuntimeError,'CATALOG_CONNECTION_OR_TIMEOUT'):
            execute({'schemas':['public','archive']})
    @patch('catalog_recipe.os.geteuid', return_value=1000)
    @patch('catalog_recipe.subprocess.run',return_value=Mock(returncode=1))
    def test_query_failure(self, *_):
        with self.assertRaisesRegex(RuntimeError,'CATALOG_QUERY_FAILED'):
            execute({'schemas':['public','archive']})
    @patch('catalog_recipe.os.geteuid', return_value=1000)
    @patch('catalog_recipe.subprocess.run')
    def test_bad_port(self, run, _):
        with patch.dict(os.environ,{'PGPORT':'0'},clear=True):
            with self.assertRaises(ValueError): execute({'schemas':['public','archive']})
        run.assert_not_called()

if __name__=='__main__': unittest.main()
