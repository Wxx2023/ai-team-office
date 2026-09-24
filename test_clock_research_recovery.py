"""Transient research recovery and clock progress independent of model work."""
import io, ssl, threading, unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
import server as app
import industry_knowledge as k
from test_fixtures import IsolatedCompany

class RecoveryTests(unittest.TestCase):
 def test_transient_failure_recovers_with_bounded_backoff(self):
  response=MagicMock();response.__enter__.return_value.read.return_value=b'content'
  opener=MagicMock();opener.open.side_effect=[URLError(TimeoutError('timeout')),response]
  with patch.object(k,'build_opener',return_value=opener),patch.object(k.time,'sleep') as sleep:
   self.assertEqual(k.fetch('https://api.crossref.org/works'),b'content')
   self.assertEqual(opener.open.call_count,2);sleep.assert_called_once_with(2)
 def test_retry_stops_after_three_attempts(self):
  opener=MagicMock();opener.open.side_effect=TimeoutError('timeout')
  with patch.object(k,'build_opener',return_value=opener),patch.object(k.time,'sleep'):
   with self.assertRaises(TimeoutError):k.fetch('https://api.crossref.org/works')
  self.assertEqual(opener.open.call_count,3)
 def test_permanent_http_and_certificate_failures_are_not_retried(self):
  for error in [HTTPError('https://export.arxiv.org',406,'Not Acceptable',{},io.BytesIO()),URLError(ssl.SSLCertVerificationError('invalid certificate'))]:
   opener=MagicMock();opener.open.side_effect=error
   with patch.object(k,'build_opener',return_value=opener),patch.object(k.time,'sleep') as sleep:
    with self.assertRaises(type(error)):k.fetch('https://export.arxiv.org/api/query')
   self.assertEqual(opener.open.call_count,1);sleep.assert_not_called()
 def test_long_rate_limit_is_not_shortened(self):
  opener=MagicMock();opener.open.side_effect=HTTPError('https://api.crossref.org',429,'Limit',{'Retry-After':'120'},io.BytesIO())
  with patch.object(k,'build_opener',return_value=opener),patch.object(k.time,'sleep') as sleep:
   with self.assertRaises(HTTPError):k.fetch('https://api.crossref.org/works')
  sleep.assert_not_called();self.assertEqual(opener.open.call_count,1)
 def test_clock_enqueues_once_while_worker_is_blocked(self):
  fixture=IsolatedCompany(app);engine=app.Engine();started=threading.Event();release=threading.Event()
  worker=threading.Thread(target=lambda:(started.set(),release.wait(10)))
  try:
   fixture.enable('enabled','briefing_enabled','meeting_enabled')
   with app.connect() as c:
    app.set_setting(c,'briefing_time','00:00');app.set_setting(c,'meeting_time','00:00')
    app.set_setting(c,'meeting_start_date','2000-01-01')
   worker.start();self.assertTrue(started.wait(2));engine.active='blocked-model-fixture'
   with patch.object(app,'backend_problem',return_value=None),patch.object(app.knowledge,'start'),patch.object(app.connectors,'maybe_sync'):
    engine.clock_tick();engine.last_schedule=0;engine.clock_tick()
   self.assertTrue(worker.is_alive())
   with app.connect() as c:
    self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE source='每日晨报'").fetchone()[0],1)
    self.assertEqual(c.execute('SELECT count(*) FROM office_meetings').fetchone()[0],1)
   self.assertIsNotNone(engine.scheduler_checked_at);self.assertIsNone(engine.scheduler_error)
  finally:
   release.set();worker.join(2);fixture.close()
 def test_paused_clock_does_not_advance_meetings(self):
  fixture=IsolatedCompany(app)
  try:
   with app.connect() as c:app.set_setting(c,'enabled',False)
   with patch.object(app.org,'tick') as meeting,patch.object(app.knowledge,'start'),patch.object(app.connectors,'maybe_sync'):
    app.Engine().clock_tick()
   meeting.assert_not_called()
  finally:fixture.close()

if __name__=='__main__':unittest.main()
