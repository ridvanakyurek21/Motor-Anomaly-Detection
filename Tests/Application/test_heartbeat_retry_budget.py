"""Deterministic PC link loss; firmware heartbeat deadline is deliberately unchanged."""
import unittest
from App.PC import gateway as G

class RetryBudgetTests(unittest.TestCase):
    def first_delivery_after_two_lost_attempts(self,retry):
        sender=G.link.Endpoint(1,2,retry_ms=retry);receiver=G.link.Endpoint(2,1)
        # One command at the head of the ordered stream; lose its first two sends.
        sender.send(b'heartbeat');attempts=[]
        def wire(frame):
            attempts.append(now)
            if len(attempts)>2:receiver.feed(frame)
            return True
        for now in range(0,601,10):
            sender.service(now,wire)
            if receiver.next_rx>1:return now
        return None
    def test_current_retry_keeps_two_losses_inside_watchdog_budget(self):
        self.assertEqual(self.first_delivery_after_two_lost_attempts(G.COMMAND_RETRY_MS),200)
    def test_previous_retry_exhausts_watchdog_budget(self):
        self.assertEqual(self.first_delivery_after_two_lost_attempts(250),500)
