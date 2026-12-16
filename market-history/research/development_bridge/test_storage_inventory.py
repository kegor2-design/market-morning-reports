import tempfile
from pathlib import Path
import unittest
from storage_inventory import scan


class InventoryTests(unittest.TestCase):
    def test_metadata_and_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / 'a.csv').write_text('abc')
            (root / 'b.json').write_text('{}')
            (root / 'note.txt').write_text('not a dataset')
            (root / '.env').write_text('secret')
            (root / 'secrets').mkdir()
            (root / 'secrets' / 'hidden.csv').write_text('hidden')
            (root / 'linked.csv').symlink_to(root / 'a.csv')
            r = scan(root, 100, 5)
            self.assertEqual(r['file_count_by_format'], {'.csv': 1, '.json': 1})
            self.assertEqual(r['logical_bytes_by_format']['.csv'], 3)
            self.assertEqual(r['omissions']['symlink'], 1)
            self.assertEqual(r['omissions']['excluded_name'], 2)
            self.assertEqual(r['event_date_coverage'], 'UNVERIFIED')

    def test_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for i in range(3): (root / f'{i}.csv').touch()
            r = scan(root, 1, 5)
            self.assertEqual(r['status'], 'PARTIAL')
            self.assertTrue(r['budget_exhausted'])
            self.assertEqual(r['entries_seen'], 1)

    def test_reject_root(self):
        with self.assertRaises(ValueError): scan('/', 100, 5)
        with self.assertRaises(ValueError): scan('relative', 100, 5)

    def test_reject_symlink_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / 'data').mkdir()
            (root / 'link').symlink_to(root / 'data', target_is_directory=True)
            with self.assertRaises(ValueError): scan(root / 'link', 100, 5)


if __name__ == '__main__': unittest.main()
