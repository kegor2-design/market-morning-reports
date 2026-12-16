import copy, json, unittest
from execution_catalog_reference import validate

BASE = {'schema':1,'classification':'EXECUTION_CATALOG_METADATA_ONLY','role':'backtest_ro','read_only':'on','matched_relations':1,'relation_cap':64,'column_cap_per_relation':200,'index_cap_per_relation':64,'relations':[{'schema_name':'archive','relation_name':'orderbook_depth_snapshot_history_2026_06','kind':'r','select_granted':True,'column_count':2,'columns':[{'attnum':1,'column_name':'symbol','data_type':'text','not_null':True},{'attnum':2,'column_name':'quote_time','data_type':'timestamp without time zone','not_null':True}],'index_count':1,'indexes':[{'index_name':'idx_sym_time','access_method':'btree','attribute_numbers':'1 2','key_column_count':2,'is_primary':False,'is_unique':False,'is_valid':True,'is_ready':True,'is_partial':False,'has_expression':False}]}]}

def raw(d): return '1\n'+json.dumps(d)+'\n'

class Catalog(unittest.TestCase):
    def setUp(self): self.d = copy.deepcopy(BASE)
    def test_symbol_constraint(self): self.assertTrue(validate(raw(self.d))['candidate_access_paths'][0]['requires_symbol_constraint'])
    def test_leading_time(self):
        self.d['relations'][0]['indexes'][0]['attribute_numbers']='2 1'
        self.assertFalse(validate(raw(self.d))['candidate_access_paths'][0]['requires_symbol_constraint'])
    def test_missing_guard(self):
        with self.assertRaises(ValueError): validate(json.dumps(self.d))
    def test_wrong_role(self):
        self.d['role']='other'
        with self.assertRaises(ValueError): validate(raw(self.d))
    def test_wrong_relation(self):
        self.d['relations'][0]['relation_name']='other'
        with self.assertRaises(ValueError): validate(raw(self.d))
    def test_partial_index(self):
        self.d['relations'][0]['indexes'][0]['is_partial']=True
        self.assertEqual(validate(raw(self.d))['candidate_access_paths'],[])
    def test_invalid_index(self):
        self.d['relations'][0]['indexes'][0]['is_valid']=False
        self.assertEqual(validate(raw(self.d))['candidate_access_paths'],[])
    def test_count(self):
        self.d['matched_relations']=2
        with self.assertRaises(ValueError): validate(raw(self.d))
    def test_include_not_key(self):
        self.d['relations'][0]['indexes'][0]['key_column_count']=1
        self.assertEqual(validate(raw(self.d))['candidate_access_paths'],[])
    def test_no_grant(self):
        self.d['relations'][0]['select_granted']=False
        self.assertEqual(validate(raw(self.d))['candidate_access_paths'],[])
    def test_duplicate(self):
        self.d['relations'].append(self.d['relations'][0]);self.d['matched_relations']=2
        with self.assertRaises(ValueError): validate(raw(self.d))
    def test_pit_unverified(self): self.assertEqual(validate(raw(self.d))['pit'],'UNVERIFIED')
    def test_duplicate_json(self):
        with self.assertRaises(ValueError): validate('1\n{"schema":1,"schema":1}')

if __name__=='__main__': unittest.main()
