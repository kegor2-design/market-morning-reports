import json
import os
import unittest
from unittest.mock import patch
from catalog_pilot import encode, publish, verify_local, REPO_ID, OWNER_ID, MAX_BYTES

RESULT = {'status':'COMPLETED','job_type':'DB_SCHEMA_AUDIT_READONLY','validated_strategy_count':0,
          'result':{'classification':'METADATA_ONLY_NOT_EXECUTION_PROOF'}}

class Pilot(unittest.TestCase):
    def test_encode(self):
        r=json.loads(encode(RESULT,'test'))
        self.assertEqual(r['signature_status'],'NOT_SIGNED')
        self.assertEqual(r['pit_status'],'UNVERIFIED')
    def test_wrong_type(self):
        with self.assertRaises(ValueError): encode(dict(RESULT,job_type='other'),'test')
    def test_size(self):
        with self.assertRaises(ValueError): encode(dict(RESULT,result=dict(RESULT['result'], extra='x'*MAX_BYTES)),'test')
    @patch('catalog_pilot.gh')
    def test_private(self, gh):
        gh.return_value=json.dumps({'id':REPO_ID,'private':False}).encode()
        with self.assertRaises(ValueError): publish(b'{}','test')
        self.assertEqual(gh.call_count,1)
    @patch('catalog_pilot.gh')
    def test_wrong_actor(self, gh):
        gh.side_effect=[json.dumps({'id':REPO_ID,'private':True}).encode(),b'1']
        with self.assertRaises(ValueError): publish(b'{}','test')
        self.assertEqual(gh.call_count,2)
    @patch('catalog_pilot.gh')
    def test_publish(self, gh):
        gh.side_effect=[json.dumps({'id':REPO_ID,'private':True}).encode(),str(OWNER_ID).encode(),b'{}']
        publish(b'{}','test')
        args=gh.call_args.args[0]; payload=json.loads(gh.call_args.kwargs['payload'])
        self.assertTrue(args[2].endswith('/execution-catalog-evidence/test.json'))
        self.assertEqual(payload['branch'],'research/inventory-evidence')
        self.assertNotIn('sha',payload)
    def test_pins(self):
        import tempfile, pathlib, shutil
        import catalog_pilot
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            for n in catalog_pilot.PINS:
                shutil.copyfile(pathlib.Path(__file__).parent/n,root/n)
                (root/n).chmod(0o600)
            verify_local(root)
            (root/'catalog_recipe.py').write_text('tamper')
            with self.assertRaises(ValueError): verify_local(root)

if __name__=='__main__': unittest.main()
