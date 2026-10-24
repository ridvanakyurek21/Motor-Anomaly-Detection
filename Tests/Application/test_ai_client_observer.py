import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from App.PC.gateway import Store
from App.PC.device_client import DeviceClient
from App.PC.api_v1 import decode_result
from App.AI.client_session_observer import ClientSessionObserver
from App.AI.session_capture import STEPS
import test_ai_raw_session as fixture


class FakeClient:
    samples_after=DeviceClient.samples_after  # Actual committed-sample SDK path.
    def __init__(self,store,source):
        self.gateway=SimpleNamespace(store=store);self.boot=1;self.closed=False
        self.source=source;self.calls=[];self.fail=False;self.persist=True;self.polls=0
    def request(self,op,arg=0,timeout=3):
        self.calls.append((op,arg))
        if self.fail:raise TimeoutError('Outcome unknown')
        name=STEPS[len(self.calls)-1]
        raw=self.source.db.execute('SELECT raw FROM messages WHERE rowid=?',(self.source.refs[name],)).fetchone()[0]
        if self.persist:self.gateway.store.message(raw)
        return decode_result(raw)
    def poll(self,seconds=0):self.polls+=1


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture.RawSessionTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/'db.sqlite','d','i','m','p');self.addCleanup(self.store.db.close)
        self.client=FakeClient(self.store,self.fixture);self.observer=ClientSessionObserver(self.client,'s')
    def start(self):
        for name in STEPS[:7]:self.observer.request_and_bind(name)
    def feed_samples(self):
        for raw, in self.fixture.db.execute('SELECT raw FROM samples ORDER BY record'):self.store.commit_sample(raw)

    def test_single_store_no_duplicate_messages_and_real_sdk_cursor(self):
        self.start();self.feed_samples()
        self.assertEqual(len(self.observer.poll_once()),2)
        self.assertEqual(self.observer.poll_once(),[])
        self.observer.request_and_bind('stop');self.observer.request_and_bind('config_after')
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0],9)
        self.assertFalse(self.observer.checkpoint()['drain_proven'])
        self.assertFalse(self.observer.checkpoint()['training_reference_eligible'])

    def test_timeout_no_automatic_retry(self):
        self.client.fail=True
        with self.assertRaises(TimeoutError):self.observer.request_and_bind('config_before')
        with self.assertRaises(RuntimeError):self.observer.request_and_bind('config_before')
        self.assertEqual(len(self.client.calls),1)

    def test_reboot_blocks(self):
        self.client.boot=2
        with self.assertRaises(ConnectionError):self.observer.poll_once()
        self.assertEqual(self.observer.state,'uncertain')

    def test_missing_persisted_reply_blocks(self):
        self.client.persist=False
        with self.assertRaises(ValueError):self.observer.request_and_bind('config_before')
        self.assertEqual(self.observer.state,'uncertain')

    def test_cancel_does_not_send_or_close(self):
        self.observer.cancel()
        self.assertEqual(self.client.calls,[]);self.assertFalse(self.client.closed)
        self.assertTrue(self.observer.checkpoint()['requires_owner_reconciliation'])

    def test_existing_history_excluded_by_initial_cursor(self):
        self.feed_samples();self.observer=ClientSessionObserver(self.client,'new')
        self.start();self.assertEqual(self.observer.poll_once(),[])
        self.assertEqual(self.observer.checkpoint()['initial_cursor'],2)

if __name__=='__main__':unittest.main()
