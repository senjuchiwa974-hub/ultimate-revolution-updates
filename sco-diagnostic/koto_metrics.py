"""Presentation and RTT observations; no inferred engine input delay."""
from collections import deque
import json
import math
from pathlib import Path
import threading
import time
from datetime import datetime, timezone


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] if ordered else None


class FrameWindow:
    def __init__(self):
        self.chains = {}

    def add(self, pid, chain, timestamp):
        if not math.isfinite(timestamp):
            return None
        key = (pid, chain)
        state = self.chains.setdefault(key, {'times': deque(maxlen=1024), 'total': 0})
        times = state['times']
        if times and timestamp <= times[-1]:
            return None
        gap_ms = (timestamp - times[-1]) * 1000 if times else None
        state['total'] += 1
        times.append(timestamp)
        while len(times) > 2 and timestamp - times[0] > 1:
            times.popleft()
        for stale in list(self.chains):
            old = self.chains[stale]['times']
            if old and timestamp - old[-1] > 2:
                del self.chains[stale]
        active = [(k, s) for k, s in self.chains.items() if k[0] == pid and s['times'] and timestamp-s['times'][-1] < .2]
        _, best = max(active, key=lambda item: len(item[1]['times']))
        t = best['times']
        if len(t) < 2:
            return None
        intervals = [(b-a)*1000 for a,b in zip(t, list(t)[1:])]
        return {'pid': pid, 'fps': (len(t)-1)/(t[-1]-t[0]),
                'frame_ms': sum(intervals)/len(intervals),
                'p95_frame_ms': percentile(intervals, .95),
                'max_frame_ms': max(intervals), 'present_index': best['total'],
                'observed_at': time.monotonic(), 'latest_gap_ms': gap_ms,
                'source': 'PresentMon/presentations', 'input_delay_frames': None}


class SessionLog:
    def __init__(self, directory, max_bytes=20*1024*1024):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        self.path = directory / ('SCO-session-' + stamp + '.jsonl')
        self.file = self.path.open('x', encoding='utf-8', buffering=65536)
        self.lock = threading.Lock()
        self.start = time.monotonic()
        self.max_bytes = max_bytes
        self.size = 0
        self.failed = None
        self.last_flush = time.monotonic()
        self.pending_bytes = 0
        self.sync_samples = 0
        self.sync_wait_samples = 0
        self.max_wait_ticks = None
        self.budgets = set()
        self.closed = False
        self.frames = []
        self.rtts = []
        self.last_rtt_time = None
        self.truncated = False
        self.write('session', schema=1, utc=datetime.now(timezone.utc).isoformat(),
                   frame_source='PresentMon/presentations',
                   rtt_source='MasterV171 memory reader; field semantics require in-game validation',
                   input_delay_frames=None, packet_loss_percent=None,
                   warning='RTT is not input delay; presentation gaps do not identify their cause.')

    def write(self, event, **values):
        with self.lock:
            if self.file is None or self.truncated:
                return
            item = {'event': event, 'elapsed_ms': round((time.monotonic()-self.start)*1000,3), **values}
            text = json.dumps(item, ensure_ascii=False, allow_nan=False) + '\n'
            if self.size + len(text.encode('utf-8')) > self.max_bytes:
                text = json.dumps({'event':'logging_limit','limit_bytes':self.max_bytes})+'\n'
                self.truncated = True
            try:
                self.file.write(text)
                count = len(text.encode('utf-8'))
                self.pending_bytes += count
                if self.pending_bytes >= 65536 or time.monotonic() - self.last_flush >= 1:
                    self.file.flush()
                    self.pending_bytes = 0
                    self.last_flush = time.monotonic()
                self.size += count
                if not self.truncated and event == 'frame' and values.get('gap_ms') is not None:
                    self.frames.append(values['gap_ms'])
                if not self.truncated and event == 'rtt' and values.get('ms') is not None:
                    self.rtts.append(values['ms'])
                if not self.truncated and event == 'sync' and values.get('sample') is not None:
                    sample = values['sample']
                    self.sync_samples += 1
                    self.sync_wait_samples += int(sample['waiting_candidate'])
                    wait = sample['consecutive_wait_ticks_candidate']
                    self.max_wait_ticks = max(self.max_wait_ticks or 0, wait)
                    self.budgets.add(sample['network_budget_frames_candidate'])
            except OSError as error:
                self.failed = str(error)
                self.file.close()
                self.file = None

    def rtt(self, measured_at, value, **details):
        if measured_at is not None and measured_at != self.last_rtt_time:
            self.last_rtt_time = measured_at
            self.write('rtt', ms=value, **details)

    def close(self):
        with self.lock:
            if self.closed:
                return self.summary
            self.closed = True
            if self.file is not None:
                self.file.close()
                self.file = None
            frames, rtts = list(self.frames), list(self.rtts)
        summary = {'schema':1, 'frame_samples':len(frames), 'p95_frame_ms':percentile(frames,.95),
                   'max_frame_ms':max(frames,default=None),
                   'presentation_gaps_over_33_3_ms':sum(x>33.3 for x in frames),
                   'rtt_samples':len(rtts), 'median_rtt_ms':percentile(rtts,.5),
                   'max_rtt_ms':max(rtts,default=None),
                   'max_rtt_step_ms':max((abs(b-a) for a,b in zip(rtts,rtts[1:])),default=None),
                   'sync_validation':'static_only', 'sync_samples':self.sync_samples,
                   'sync_wait_samples':self.sync_wait_samples,
                   'max_consecutive_wait_ticks_candidate':self.max_wait_ticks,
                   'network_budget_frames_candidates':sorted(self.budgets),
                   'resend_count':None, 'resend_request_count':None,
                   'input_delay_frames':None, 'packet_loss_percent':None,
                   'truncated':self.truncated, 'write_error':self.failed,
                   'conclusion':'Observations only. No cause of online instability established automatically.'}
        self.summary = summary
        self.path.with_suffix('.summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        return summary
