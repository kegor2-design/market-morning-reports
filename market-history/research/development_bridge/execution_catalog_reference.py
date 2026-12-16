"""Offline validation of the fixed execution catalog result. No database or transport calls."""
import json
import re

PUBLIC = frozenset(('second_data','five_sec_data','orderbook_l1','orderbook_depth_snapshot',
                    'paper_trade','paper_branch_decision_log','trade_signal','domestic_daily_price','ranking_rest_final'))
ARCHIVE = frozenset(('second_data_history','five_sec_data_history','orderbook_l1_history','orderbook_depth_snapshot_history'))
MONTHLY = re.compile(r'(?:orderbook_l1_history|orderbook_depth_snapshot_history)_[0-9]{4}_(?:0[1-9]|1[0-2])\Z')
IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,62}\Z')
MAX_BYTES = 2_000_000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def obj(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), 'duplicate JSON key')
    return d


def identifier(s):
    return isinstance(s, str) and IDENT.fullmatch(s) is not None


def scope(s, n):
    return ((s == 'public' and n in PUBLIC) or
            (s == 'archive' and (n in ARCHIVE or MONTHLY.fullmatch(n))))


def bounded_count(n, rows, cap):
    return type(n) is int and n >= 0 and isinstance(rows, list) and len(rows) == min(n, cap)


def validate(raw):
    """Return metadata and conservative candidate access paths, never PIT certification."""
    require(isinstance(raw, str) and len(raw.encode('utf-8')) <= MAX_BYTES, 'invalid output size')
    lines = raw.strip().splitlines()
    require(len(lines) == 2 and lines[0] == '1', 'missing read-only guard')
    d = json.loads(lines[1], object_pairs_hook=obj)
    require(isinstance(d, dict) and set(d) == {'schema','classification','role','read_only','matched_relations','relation_cap','column_cap_per_relation','index_cap_per_relation','relations'}, 'unexpected result fields')
    require(type(d['schema']) is int and d['schema'] == 1 and d['classification'] == 'EXECUTION_CATALOG_METADATA_ONLY' and d['role'] == 'backtest_ro' and d['read_only'] == 'on', 'guard mismatch')
    require((d['relation_cap'],d['column_cap_per_relation'],d['index_cap_per_relation']) == (64,200,64), 'cap mismatch')
    require(bounded_count(d['matched_relations'],d['relations'],64), 'relation count mismatch')
    seen = set()
    candidates = []
    truncated = d['matched_relations'] > 64
    for r in d['relations']:
        require(isinstance(r,dict) and set(r) == {'schema_name','relation_name','kind','select_granted','column_count','columns','index_count','indexes'}, 'invalid relation fields')
        s,n = r['schema_name'],r['relation_name']
        require(identifier(s) and identifier(n) and scope(s,n) and (s,n) not in seen, 'relation outside scope or duplicate')
        seen.add((s,n))
        require(r['kind'] in ('r','p','m','v') and type(r['select_granted']) is bool, 'invalid relation metadata')
        require(bounded_count(r['column_count'],r['columns'],200) and bounded_count(r['index_count'],r['indexes'],64), 'metadata count mismatch')
        truncated |= r['column_count'] > 200 or r['index_count'] > 64
        cols, names = {}, set()
        for c in r['columns']:
            require(isinstance(c,dict) and set(c) == {'attnum','column_name','data_type','not_null'}, 'invalid column fields')
            require(type(c['attnum']) is int and 0 < c['attnum'] <= 32767 and c['attnum'] not in cols and identifier(c['column_name']) and c['column_name'] not in names, 'invalid or duplicate column')
            require(isinstance(c['data_type'],str) and 0 < len(c['data_type']) <= 160 and type(c['not_null']) is bool, 'invalid column type')
            cols[c['attnum']] = c
            names.add(c['column_name'])
        idxs = set()
        for i in r['indexes']:
            require(isinstance(i,dict) and set(i) == {'index_name','access_method','attribute_numbers','key_column_count','is_primary','is_unique','is_valid','is_ready','is_partial','has_expression'}, 'invalid index fields')
            require(identifier(i['index_name']) and i['index_name'] not in idxs and identifier(i['access_method']), 'invalid index identity')
            idxs.add(i['index_name'])
            flags = ('is_primary','is_unique','is_valid','is_ready','is_partial','has_expression')
            require(all(type(i[k]) is bool for k in flags), 'invalid index flags')
            require(isinstance(i['attribute_numbers'],str) and re.fullmatch(r'-?\d+(?: -?\d+){0,63}',i['attribute_numbers']) is not None, 'invalid index keys')
            keys = list(map(int,i['attribute_numbers'].split()))
            require(type(i['key_column_count']) is int and 1 <= i['key_column_count'] <= len(keys), 'invalid key count')
            keys = keys[:i['key_column_count']]
            if not (r['select_granted'] and r['kind'] == 'r' and i['access_method']=='btree' and i['is_valid'] and i['is_ready'] and not i['is_partial'] and not i['has_expression'] and all(k in cols for k in keys)):
                continue
            keycols = [cols[k] for k in keys]
            pos = 1 if len(keycols)>1 and keycols[0]['column_name']=='symbol' else 0
            c = keycols[pos]
            if c['column_name'] in ('event_time','bucket_time','quote_time','received_at','decision_time','entry_time','market_date','created_at') and (c['data_type']=='date' or c['data_type'].startswith('timestamp')):
                candidates.append({'schema':s,'relation':n,'index':i['index_name'],'time_column':c['column_name'],'requires_symbol_constraint':pos==1})
    return {'metadata':d,'truncated':bool(truncated),'candidate_access_paths':candidates,'coverage':'UNVERIFIED','pit':'UNVERIFIED','classification':'METADATA_ONLY_NOT_EXECUTION_PROOF'}
