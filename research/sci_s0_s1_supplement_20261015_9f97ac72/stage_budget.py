"""Persistent whole-stage deadline, separate from the cumulative 24-fit ledger.

First controlled entry fixes a UTC deadline 3600s later. Between-call/restart
idle time is conservatively charged too; a new process cannot refresh it.
Missing/truncated ledgers, unfinished operations and clock rollback fail closed.
Production watchdog/Windows job integration remains NOT_RUN in this delivery.
"""
import json
import math
import os
import threading
import time
from pathlib import Path
from sci_core import VERSION, canonical_json, require


class StageBudget:
    def __init__(self, path, *, expected_path, fit_ledger_path, namespace='REAL_SCI_STAGE',
                 clock=time.time, monotonic=time.perf_counter, timer_factory=threading.Timer):
        self.path = Path(path)
        require(self.path.resolve() == Path(expected_path).resolve(), 'WRONG_STAGE_BUDGET_PATH')
        self.fit_path = str(Path(fit_ledger_path).resolve())
        self.namespace = namespace
        self.clock, self.monotonic, self.timer_factory = clock, monotonic, timer_factory
        self.handle = self.timer = None

    def _append(self, event):
        self.handle.seek(0, 2)
        self.handle.write(canonical_json(event) + b'\n')
        self.handle.flush()
        os.fsync(self.handle.fileno())

    def __enter__(self):
        self.entry_utc, self.entry_mono = self.clock(), self.monotonic()
        self.handle = self.path.open('r+b')  # no automatic initialization/reset
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            content = self.handle.read()
            require(content.endswith(b'\n'), 'TRUNCATED_STAGE_LEDGER')
            events = [json.loads(line) for line in content.splitlines()]
            init = events[0]
            require(init.get('event') == 'INIT' and init.get('version') == VERSION and
                    init.get('namespace') == self.namespace and init.get('wall_limit_seconds') == 3600,
                    'WRONG_STAGE_LEDGER')
            require(init.get('fit_ledger_path') == self.fit_path, 'STAGE_FIT_LEDGER_BINDING')
            begins, ends, last_utc, deadline = {}, {}, None, None
            active = None
            for e in events[1:]:
                timestamp = e.get('at_utc')
                require(type(timestamp) in (int, float) and math.isfinite(timestamp), 'BAD_STAGE_TIME')
                require(last_utc is None or timestamp >= last_utc, 'STAGE_CLOCK_ROLLBACK')
                last_utc = timestamp
                if e['event'] == 'BEGIN':
                    require(active is None and e['operation_id'] == len(begins) + 1, 'STAGE_SEQUENCE')
                    if deadline is None:
                        deadline = e['deadline_utc']
                        require(deadline == timestamp + 3600, 'STAGE_DEADLINE_MUTATION')
                    require(e['deadline_utc'] == deadline, 'STAGE_DEADLINE_MUTATION')
                    active = e['operation_id']; begins[active] = e
                elif e['event'] == 'CHECKPOINT':
                    require(active == e['operation_id'], 'STAGE_CHECKPOINT_SEQUENCE')
                elif e['event'] == 'END':
                    require(active == e['operation_id'], 'STAGE_END_SEQUENCE')
                    require(e['status'] in ('FINISHED', 'FAILED'), 'STAGE_END_STATUS')
                    ends[active] = e; active = None
                else:
                    raise ValueError('UNKNOWN_STAGE_EVENT')
            require(active is None, 'UNFINISHED_STAGE_REQUIRES_REVIEW')
            require(last_utc is None or self.entry_utc >= last_utc, 'STAGE_CLOCK_ROLLBACK')
            self.deadline = deadline if deadline is not None else self.entry_utc + 3600
            self.operation_id = len(begins) + 1
            self.last_utc = self.entry_utc
            require(self.remaining() > 0, 'STAGE_WALL_BUDGET_EXHAUSTED')
            self._append({'event': 'BEGIN', 'operation_id': self.operation_id, 'at_utc': self.entry_utc,
                          'deadline_utc': self.deadline, 'scope': 'ALL_CONTROLLED_STAGE_WORK',
                          'idle_between_operations_charged': True})
            self.timer = self.timer_factory(self.remaining(), lambda: os._exit(124))
            self.timer.daemon = True
            self.timer.start()
            return self
        except BaseException:
            if self.timer is not None:
                self.timer.cancel()
            self.handle.close(); self.handle = None
            raise

    def remaining(self):
        utc, mono = self.clock(), self.monotonic()
        require(utc >= self.last_utc and mono >= self.entry_mono, 'STAGE_CLOCK_ROLLBACK')
        self.last_utc = utc
        # Monotonic elapsed prevents a same-process wall-clock rollback extending a lease.
        effective_now = max(utc, self.entry_utc + mono - self.entry_mono)
        return self.deadline - effective_now

    def checkpoint(self, phase):
        remaining = self.remaining()
        require(remaining > 0, 'STAGE_WALL_BUDGET_EXHAUSTED')
        self._append({'event': 'CHECKPOINT', 'operation_id': self.operation_id,
                      'phase': phase, 'at_utc': self.last_utc, 'remaining_seconds': remaining})

    def __exit__(self, exc_type, exc, tb):
        budget_error = None
        try:
            try:
                require(self.remaining() > 0, 'STAGE_WALL_BUDGET_EXHAUSTED')
            except BaseException as error:
                budget_error = error
            self._append({'event': 'END', 'operation_id': self.operation_id,
                          'at_utc': self.last_utc, 'deadline_utc': self.deadline,
                          'status': 'FAILED' if exc is not None or budget_error else 'FINISHED',
                          'failure': repr(exc or budget_error) if exc or budget_error else None,
                          'controlled_operation_wall_seconds': self.monotonic() - self.entry_mono})
        finally:
            if self.timer is not None:
                self.timer.cancel()
            self.handle.close(); self.handle = None
        if budget_error is not None and exc is None:
            raise budget_error
        return False
