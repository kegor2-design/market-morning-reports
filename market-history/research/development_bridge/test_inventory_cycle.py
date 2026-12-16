import unittest
from unittest.mock import patch
import json
import base64
from inventory_cycle import blob_hash, sanitized, publish, ROOTS, catalog_summary, device_summary


class CycleTests(unittest.TestCase):
    def test_blob(self):
        self.assertEqual(blob_hash(b''), 'e69de29bb2d1d6434b8b29ae775ad8c2e48c5391')

    def test_sanitization(self):
        x = sanitized({'status': 'METADATA_COLLECTED', 'devices': {'secret': 'x'}, 'roots': [
            {'root': ROOTS['archive'], 'status': 'PARTIAL', 'file_count_by_format': {'.csv': 2}, 'secret': 'x'},
            {'root': '/secret', 'status': 'OK'}]}, True, 'private catalog')
        self.assertEqual(x['roots']['archive']['status'], 'PARTIAL')
        self.assertEqual(x['roots']['domestic']['status'], 'UNAVAILABLE')
        self.assertNotIn('secret', json.dumps(x))
        self.assertNotIn('private catalog', json.dumps(x))
        self.assertEqual(x['full_inventory'], 'NOT_CERTIFIED')

    def test_catalog(self):
        output = '1\nbacktest_ro\ton\t160000\t2026-12-16\npublic\t1\npublic\tdomestic_daily_price\tr\tf\t42\t8192\tpg_default\tt\n1\t5000\n'
        x = catalog_summary(output)
        self.assertEqual(x['returned_relations'][0]['estimated_rows'], 42)
        self.assertEqual(sanitized({}, True, output)['db_catalog_status'], 'QUERY_COMPLETED')
        with self.assertRaises(ValueError): catalog_summary(output.replace('1\t5000', '2\t5000'))

    def test_device_redaction(self):
        x = device_summary({'devices': {'data': {'blockdevices': [{'name': 'sda', 'size': 50, 'rota': False, 'mountpoints': ['/secret'], 'model': 'private'}]}}})
        self.assertEqual(x, [{'name': 'sda', 'size': 50, 'rota': False}])

    def test_db_failure(self):
        self.assertIsNone(sanitized({}, False, 'error')['db_catalog_sha256'])

    @patch('inventory_cycle.run', return_value=(0, '{"id":1494708193,"private":false}', ''))
    def test_public_repo_denied(self, run):
        with self.assertRaises(RuntimeError): publish({}, 'fixture')
        self.assertEqual(run.call_count, 1)

    @patch('inventory_cycle.run', side_effect=[(0, '{"id":1494708193,"private":true}', ''), (0, '42', '')])
    def test_wrong_owner_denied(self, run):
        with self.assertRaises(RuntimeError): publish({}, 'fixture')
        self.assertEqual(run.call_count, 2)

    @patch('inventory_cycle.run', side_effect=[(0, '{"id":1494708193,"private":true}', ''), (0, '260202940', ''), (0, '', '')])
    def test_publish_fixed_nonexecuting_branch(self, run):
        publish({'status': 'PARTIAL'}, 'fixture')
        args, kwargs = run.call_args
        self.assertIn('repos/kegor2-design/mydream2000-research-bridge/contents/inventory-evidence/fixture.json', args[0])
        payload = json.loads(kwargs['stdin'])
        self.assertEqual(payload['branch'], 'research/inventory-evidence')
        self.assertNotIn('sha', payload)
        self.assertEqual(json.loads(base64.b64decode(payload['content'])), {'status': 'PARTIAL'})


if __name__ == '__main__': unittest.main()
