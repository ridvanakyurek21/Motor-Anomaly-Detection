import unittest
from dataclasses import FrozenInstanceError
from App.AI.acquisition_model import AcquisitionModel


class AcquisitionModelTests(unittest.TestCase):
    def new(self,**kw):
        m=AcquisitionModel(1,**kw);m.start(10,1);return m
    def put(self,m,n):
        m.begin_read(0);m.finish_read(0,n);m.publish(0);m.take();self.assertTrue(m.append())

    def test_stop_at_every_pipeline_stage(self):
        for stop_at in range(5):
            m=self.new();actions=[lambda:m.begin_read(0),lambda:m.finish_read(0,7),lambda:m.publish(0),m.take,m.append]
            # Stop after a read has begun, up to final spool append.
            for i,action in enumerate(actions):
                action()
                if i==stop_at:
                    m.stop(1)
                    if i<4:
                        with self.assertRaises(ValueError):m.seal()
            c=m.seal();self.assertEqual((c.count,c.first_record,c.last_record),(1,1,1))

    def test_empty_and_repeated_stop(self):
        m=self.new();m.stop(1);c=m.seal()
        self.assertEqual((c.count,c.first_record,c.last_record),(0,None,None))
        self.assertEqual(m.stop(1),c);self.assertIs(m.seal(),c)
        with self.assertRaises(FrozenInstanceError):c.end_cursor=99

    def test_capacity_keeps_transit_until_ack(self):
        m=self.new(capacity=1);self.put(m,1)
        m.begin_read(0);m.finish_read(0,2);m.publish(0);m.take();m.stop(1)
        self.assertFalse(m.append())
        with self.assertRaises(ValueError):m.seal()
        m.stored_ack(1,1);self.assertTrue(m.append());c=m.seal()
        self.assertEqual(c.last_record,2)

    def test_release_requires_commit_and_new_start_keeps_numbering(self):
        m=self.new();self.put(m,1);m.stop(1);c=m.seal()
        with self.assertRaises(ValueError):m.start(11,1)
        with self.assertRaises(ValueError):m.consume_closure(1,1)
        m.stored_ack(1,1);m.consume_closure(1,1);self.assertEqual(m.start(11,2),2)
        self.put(m,2);m.stop(2);self.assertEqual(m.seal().first_record,2)
        self.assertEqual(c.last_record,1)

    def test_start_retry_and_config_mismatch(self):
        m=self.new();self.assertEqual(m.start(10,1),1)
        with self.assertRaises(ValueError):m.start(10,2)
        m.stop(1)
        with self.assertRaises(ValueError):m.start(11,1)
        with self.assertRaises(ValueError):m.begin_read(0)

    def test_two_producers_and_transit_block_sealing(self):
        m=self.new();m.begin_read(0);m.begin_read(1);m.stop(1)
        m.finish_read(0,None);m.publish(0);m.take();m.append()
        with self.assertRaises(ValueError):m.seal()
        m.finish_read(1,2);m.publish(1);m.take()
        with self.assertRaises(ValueError):m.seal()
        m.append();self.assertEqual(m.seal().count,2)

    def test_reboot_and_wrong_ack(self):
        m=self.new();self.put(m,1)
        with self.assertRaises(ValueError):m.stored_ack(2,1)
        with self.assertRaises(ValueError):m.stored_ack(1,2)
        m.interrupt()
        with self.assertRaises(ValueError):m.seal()
        with self.assertRaises(ValueError):m.start(10,1)

    def test_identity_exhaustion(self):
        m=self.new(max_record=1);self.put(m,1)
        m.begin_read(0);m.finish_read(0,2);m.publish(0);m.take();m.stop(1)
        with self.assertRaises(ValueError):m.append()
        with self.assertRaises(ValueError):m.seal()
        m=self.new(max_acquisition=1);m.stop(1);m.seal();m.consume_closure(1,1)
        with self.assertRaises(ValueError):m.start(11,1)

if __name__=='__main__':unittest.main()
