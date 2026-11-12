"""Sequential reference model for a proposed acquisition protocol; not firmware."""
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Closure:
    boot: int
    acquisition_id: int
    config_revision: int
    start_cursor: int
    end_cursor: int
    count: int
    first_record: int | None
    last_record: int | None


class AcquisitionModel:
    def __init__(self,boot,*,capacity=4,max_record=0xFFFFFFFE,max_acquisition=0xFFFFFFFF):
        if any(type(x) is not int or x<1 for x in (boot,capacity,max_record,max_acquisition)):
            raise ValueError('Positive integer bounds required')
        self.boot=boot;self.capacity=capacity;self.max_record=max_record;self.max_acquisition=max_acquisition
        self.state='IDLE';self.acquisition_id=0;self.next_record=1;self.committed=0
        self.reading=set();self.held={};self.queue=deque();self.transit=None;self.spool=deque()
        self.start_token=None;self.config_revision=None;self.start_cursor=0;self.closure=None
        self.consumed=False

    def start(self,token,config_revision):
        if type(token) is not int or token<1 or type(config_revision) is not int or config_revision<1:raise ValueError('Valid request/config required')
        if self.state=='INTERRUPTED':raise ValueError('Old boot is interrupted')
        if token==self.start_token:
            if config_revision!=self.config_revision:raise ValueError('Retry changed configuration')
            return self.acquisition_id
        if self.start_token is not None and token<self.start_token:raise ValueError('Stale start token')
        if self.state!='IDLE' and not (self.state=='SEALED' and self.consumed):raise ValueError('Previous acquisition not released')
        if self.acquisition_id>=self.max_acquisition or self.next_record>self.max_record:raise ValueError('Identity exhausted')
        if self.reading or self.held or self.queue or self.transit is not None or self.spool:raise ValueError('Pending previous data')
        self.acquisition_id+=1;self.start_token=token;self.config_revision=config_revision
        self.start_cursor=self.next_record-1;self.closure=None;self.consumed=False;self.state='RUNNING'
        return self.acquisition_id

    def begin_read(self,producer):
        if producer not in (0,1) or self.state!='RUNNING' or producer in self.reading or producer in self.held:raise ValueError('Producer cannot start')
        self.reading.add(producer)

    def finish_read(self,producer,value):
        if self.state not in ('RUNNING','DRAINING') or producer not in self.reading:raise ValueError('No pending read')
        self.reading.remove(producer);self.held[producer]=value

    def publish(self,producer):
        if self.state not in ('RUNNING','DRAINING') or producer not in self.held:raise ValueError('No held sample')
        self.queue.append(self.held.pop(producer))

    def stop(self,acquisition_id):
        if acquisition_id!=self.acquisition_id or self.state not in ('RUNNING','DRAINING','SEALED'):raise ValueError('Wrong acquisition/state')
        if self.state=='RUNNING':self.state='DRAINING'
        return self.closure

    def take(self):
        if self.state not in ('RUNNING','DRAINING') or self.transit is not None or not self.queue:raise ValueError('Cannot dequeue')
        # Tuple wraps value so None is a valid sample value, not the empty sentinel.
        self.transit=(self.queue.popleft(),)

    def append(self):
        if self.state not in ('RUNNING','DRAINING') or self.transit is None:raise ValueError('No in-flight sample')
        if self.next_record>self.max_record:raise ValueError('Record exhausted; cannot seal with pending sample')
        if len(self.spool)>=self.capacity:return False
        self.spool.append((self.next_record,self.transit[0]));self.next_record+=1;self.transit=None
        return True

    def seal(self):
        if self.state=='SEALED':return self.closure
        if self.state!='DRAINING' or self.reading or self.held or self.queue or self.transit is not None:raise ValueError('Producers/queue/transit not drained')
        end=self.next_record-1;count=end-self.start_cursor
        self.closure=Closure(self.boot,self.acquisition_id,self.config_revision,self.start_cursor,end,count,
                             self.start_cursor+1 if count else None,end if count else None)
        self.state='SEALED';return self.closure

    def stored_ack(self,boot,record):
        if self.state=='INTERRUPTED' or boot!=self.boot or type(record) is not int or not 0<=record<self.next_record:raise ValueError('Invalid committed ACK')
        # Model assumes ACK represents a verified contiguous durable DB cursor.
        self.committed=max(self.committed,record)
        while self.spool and self.spool[0][0]<=self.committed:self.spool.popleft()

    def consume_closure(self,boot,acquisition_id):
        if self.state!='SEALED' or boot!=self.boot or acquisition_id!=self.acquisition_id or self.committed<self.closure.end_cursor:
            raise ValueError('Sealed identity and durable record coverage required')
        self.consumed=True

    def interrupt(self):
        self.state='INTERRUPTED'  # Old object never starts a new boot or silently resumes.
