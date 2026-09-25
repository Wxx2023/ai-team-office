"""Synthetic provider artifacts only: no production database, credentials or network."""
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import model_router as router
import usage_metering as meter


class Connection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


class MeteringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        def connect():
            c = sqlite3.connect(self.root / 'test.sqlite', factory=Connection)
            c.row_factory = sqlite3.Row
            return c
        self.app = SimpleNamespace(connect=connect, LOCK=threading.RLock(), now=lambda: '2026-09-20T12:00:00+08:00',
            find_codex=lambda: 'fake-codex', QuotaError=type('QuotaError',(RuntimeError,),{}),
            TransientError=type('TransientError',(RuntimeError,),{}),
            learning=SimpleNamespace(normalize_notes=lambda result, notes: result),
            repair_enums=lambda result, schema, notes: result,
            validate_schema=lambda result, schema: None if result.get('ok') else 'missing ok',
            event=lambda c, tid, role, kind, detail: c.execute('INSERT INTO events VALUES(?,?,?,?,?)',(tid,role,kind,detail,'2026-09-20T12:00:00+08:00')))
        with connect() as c:
            c.executescript('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE tasks(id TEXT,status TEXT); CREATE TABLE events(task TEXT,role TEXT,kind TEXT,detail TEXT,created_at TEXT);')
            router.init(c)
            c.execute("INSERT INTO tasks VALUES('task','running')")
            self.app.event(c,'task','sales','started','test')
        self.task={'id':'task','role':'sales'}
        self.cfg={'provider':'deepseek','deepseek_api_key':'fake-key','deepseek_model':'test-model','auto_fallback':False,'local_fallback':True,'daily_limit':10}
        self.rd=self.root/'run';self.rd.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def price(self,c,**updates):
        p=dict(provider='deepseek',model='test-model',currency='CNY',effective_date='2026-09-01',input_per_million=2,cached_input_per_million=0.2,output_per_million=4)
        p.update(updates)
        return meter.save_config(c,self.app,{'prices':[p]})

    def finish(self,c,ident,usage,status='completed',provider='deepseek',model='test-model'):
        meter.begin(c,self.app,ident,'task',provider,model)
        meter.finish(c,self.app,ident,status,120,usage)
        return dict(c.execute('SELECT * FROM usage_attempts WHERE attempt_id=?',(ident,)).fetchone())

    def test_actual_usage_and_cache_price_saved_with_version(self):
        with self.app.connect() as c:
            self.price(c)
            r=self.finish(c,1,{'input_tokens':1000,'cached_input_tokens':800,'output_tokens':100,'total_tokens':1100})
            self.assertAlmostEqual(r['estimated_cost_cny'],0.00096)
            self.assertEqual(r['usage_status'],'reported')
            self.assertIsNotNone(r['price_version'])
            self.price(c,input_per_million=100)
            self.assertAlmostEqual(c.execute('SELECT estimated_cost_cny FROM usage_attempts').fetchone()[0],0.00096)

    def test_unknown_usage_not_zero_and_missing_price_count_independent(self):
        with self.app.connect() as c:
            self.finish(c,1,{})
            self.finish(c,2,{'input_tokens':20,'output_tokens':10})
            s=meter.snapshot(c,self.app)['today']
            self.assertIsNone(s['known_estimated_cost_cny'])
            self.assertEqual((s['usage_missing'],s['price_missing'],s['cost_unknown']),(1,2,2))
            self.assertEqual(s['reported_input_tokens'],20)

    def test_calendar_month_excludes_previous_month_and_future_day(self):
        with self.app.connect() as c:
            for ident, when in enumerate(('2026-08-31T12:00:00+08:00','2026-09-01T12:00:00+08:00','2026-09-20T12:00:00+08:00','2026-09-21T12:00:00+08:00'), 100):
                self.finish(c,ident,{})
                c.execute('UPDATE usage_attempts SET started_at=? WHERE attempt_id=?',(when,ident))
            data=meter.snapshot(c,self.app)
            self.assertEqual(data['this_month']['attempts'],2)
            self.assertEqual(data['today']['attempts'],1)
            self.assertEqual(data['last_30_days']['attempts'],3)
            self.assertIsNone(data['this_month']['known_estimated_cost_cny'])

    def test_missing_cache_rate_split_never_assumes_zero(self):
        with self.app.connect() as c:
            self.price(c)
            r=self.finish(c,1,{'input_tokens':100,'output_tokens':50})
            self.assertIsNone(r['estimated_cost_cny'])
            self.assertEqual(r['cost_status'],'cache_usage_unknown')
            self.price(c,cached_input_per_million=2)
            r=self.finish(c,2,{'input_tokens':100,'output_tokens':50})
            self.assertAlmostEqual(r['estimated_cost_cny'],0.0004)
            self.assertIsNone(r['cached_input_tokens'])

    def test_invalid_counters_and_future_price_not_used(self):
        with self.app.connect() as c:
            self.price(c,effective_date='2027-01-01')
            r=self.finish(c,1,{'input_tokens':10,'cached_input_tokens':11,'output_tokens':3})
            self.assertEqual(r['cost_status'],'usage_invalid')
            self.assertIsNone(r['price_version'])
            r=self.finish(c,2,{'input_tokens':-1,'output_tokens':True})
            self.assertEqual(r['usage_status'],'unknown')

    def test_read_deepseek_ollama_and_codex_artifacts(self):
        (self.rd/'response.json').write_text(json.dumps({'model':'reported-model','usage':{'prompt_tokens':50,'prompt_cache_hit_tokens':20,'prompt_cache_miss_tokens':30,'completion_tokens':10,'total_tokens':60}}))
        d=meter.read_usage(self.rd,'deepseek')
        self.assertEqual((d['input_tokens'],d['cached_input_tokens'],d['model']),(50,20,'reported-model'))
        self.assertEqual(d['raw_usage']['prompt_cache_miss_tokens'],30)
        meter.capture_payload(self.rd,'local',{'model':'local-test','prompt_eval_count':22,'eval_count':12})
        self.assertEqual(meter.read_usage(self.rd,'local')['output_tokens'],12)
        (self.rd/'events.jsonl').write_text('\n'.join(['invalid',json.dumps({'type':'turn.started'}),json.dumps({'type':'turn.completed','usage':{'input_tokens':100,'cached_input_tokens':80,'output_tokens':20}}),json.dumps({'type':'turn.completed','usage':{'input_tokens':50,'cached_input_tokens':20,'output_tokens':10}})]))
        meter.capture_model(self.rd,'codex','model-from-invocation')
        d=meter.read_usage(self.rd,'codex')
        self.assertEqual((d['input_tokens'],d['output_tokens'],d['cached_input_tokens'],d['model']),(150,30,100,'model-from-invocation'))
        self.assertIsNone(d['total_tokens'])

    def test_stale_retry_artifacts_are_not_counted(self):
        meter.capture_payload(self.rd,'deepseek',{'usage':{'prompt_tokens':100,'completion_tokens':20}})
        stamp=meter.artifact_stamp(self.rd,'deepseek')
        self.assertIsNone(meter.read_usage(self.rd,'deepseek',stamp)['input_tokens'])

    def test_failed_format_keeps_cost_and_local_fallback_records_own_attempt(self):
        def bad(rd,*args):
            meter.capture_payload(rd,'deepseek',{'usage':{'prompt_tokens':1000,'prompt_cache_hit_tokens':800,'completion_tokens':100}})
            return {'not_ok':True}
        def local(rd,*args):
            meter.capture_payload(rd,'local',{'model':router.LOCAL_MODEL,'prompt_eval_count':42,'eval_count':12})
            return {'ok':True}
        with self.app.connect() as c:self.price(c)
        with patch.object(router,'local_run',side_effect=local):
            result=router.run(SimpleNamespace(run_deepseek=bad),self.app,self.task,self.rd,'synthetic',{},self.cfg)
        self.assertTrue(result['ok'])
        with self.app.connect() as c:
            rows=[dict(r) for r in c.execute('SELECT * FROM usage_attempts ORDER BY attempt_id')]
        self.assertEqual([r['status'] for r in rows],['failed','completed'])
        self.assertAlmostEqual(rows[0]['estimated_cost_cny'],0.00096)
        self.assertEqual(rows[1]['input_tokens'],42)
        self.assertTrue(all(r['ended_at'] and r['elapsed_ms'] is not None for r in rows))

    def test_cancelled_attempt_stays_unknown_and_does_not_fallback(self):
        cfg=dict(self.cfg,provider='local')
        with patch.object(router,'local_run',side_effect=router.CancelledError('cancel')):
            with self.assertRaises(router.CancelledError):
                router.run(SimpleNamespace(),self.app,self.task,self.rd,'synthetic',{},cfg)
        with self.app.connect() as c:
            r=dict(c.execute('SELECT * FROM usage_attempts').fetchone())
        self.assertEqual(r['status'],'cancelled')
        self.assertIsNone(r['input_tokens'])

    def test_budget_known_estimate_skips_cloud_keeps_local_and_zero_is_off(self):
        with self.app.connect() as c:
            self.price(c)
            self.finish(c,500,{'input_tokens':1000000,'cached_input_tokens':0,'output_tokens':0})
            meter.save_config(c,self.app,{'daily_estimate_cap_cny':1})
            self.assertIsNotNone(meter.budget_check(c,self.app,'deepseek'))
            self.assertIsNone(meter.budget_check(c,self.app,'local'))
        cloud=unittest.mock.Mock(side_effect=AssertionError('cloud must not run'))
        with patch.object(router,'local_run',return_value={'ok':True}):
            router.run(SimpleNamespace(run_deepseek=cloud),self.app,self.task,self.rd,'synthetic',{},self.cfg)
        cloud.assert_not_called()
        with self.app.connect() as c:
            meter.save_config(c,self.app,{'daily_estimate_cap_cny':0})
            self.assertIsNone(meter.budget_check(c,self.app,'deepseek'))

    def test_calls_cap_still_applies_to_fallback(self):
        def failure(*args):raise RuntimeError('synthetic failure')
        with patch.object(router,'local_run') as local:
            with self.assertRaises(router.BudgetError):
                router.run(SimpleNamespace(run_deepseek=failure),self.app,self.task,self.rd,'test',{},dict(self.cfg,daily_limit=1))
            local.assert_not_called()
        with self.app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM usage_attempts').fetchone()[0],1)

    def test_config_validation_atomic_and_secrets_rejected(self):
        with self.app.connect() as c:
            for b in ({'api_key':'secret'},{'daily_estimate_cap_cny':float('nan')},{'prices':[{'provider':'bad'}]}):
                with self.assertRaises(ValueError):meter.save_config(c,self.app,b)
            self.assertEqual(c.execute('SELECT count(*) FROM usage_prices').fetchone()[0],0)

    def test_restart_marks_interrupted_without_inventing_counters_or_elapsed(self):
        with self.app.connect() as c:
            meter.begin(c,self.app,1,'task','deepseek','test-model')
            self.assertEqual(meter.recover_interrupted(c,self.app),1)
            self.assertEqual(meter.recover_interrupted(c,self.app),0)
            r=dict(c.execute('SELECT * FROM usage_attempts').fetchone())
            self.assertEqual(r['status'],'interrupted')
            self.assertIsNone(r['elapsed_ms'])
            self.assertIsNone(r['input_tokens'])
            self.assertEqual(meter.snapshot(c,self.app)['today']['interrupted'],1)


if __name__=='__main__':unittest.main()
