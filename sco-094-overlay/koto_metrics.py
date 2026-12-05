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
    def __init__(self, detail_interval=0.0):
        self.chains = {}
        self.detail_interval = detail_interval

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
        best_key, best = max(active, key=lambda item: len(item[1]['times']))
        # Do not attribute gaps from a secondary swap chain to the main chain.
        if best_key != key:
            return None
        t = best['times']
        if len(t) < 2:
            return None
        cached = best.get('detail')
        if cached is None or timestamp-best['detail_at'] >= self.detail_interval or (gap_ms or 0)>33.3:
            intervals = [(b-a)*1000 for a,b in zip(t, list(t)[1:])]
            cached = {'fps': (len(t)-1)/(t[-1]-t[0]),
                      'frame_ms': sum(intervals)/len(intervals),
                      'p95_frame_ms': percentile(intervals, .95), 'max_frame_ms': max(intervals)}
            best['detail'], best['detail_at'] = cached, timestamp
        return {**cached, 'pid': pid, 'chain': chain, 'present_index': best['total'],
                'observed_at': time.monotonic(), 'latest_gap_ms': gap_ms,
                'source': 'PresentMon/presentations', 'input_delay_frames': None}


class SessionLog:
    def __init__(self, directory, max_bytes=20*1024*1024, *, mode='koto'):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        self.path = directory / ('SCO-session-' + stamp + '.jsonl')
        self.file = self.path.open('x', encoding='utf-8')
        self.lock = threading.Lock()
        self.start = time.monotonic()
        self.last_flush = self.start
        self.max_bytes = max_bytes
        self.size = 0
        self.failed = None
        self.frames = []
        self.display_gaps = []
        self.gpu_samples = []
        self.dropped = 0
        self.drop_known = 0
        self.mode = mode
        self.rtts = []
        self.last_rtt_time = None
        self.truncated = False
        self.write('session', schema=2, mode=mode, utc=datetime.now(timezone.utc).isoformat(),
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
                # Buffer routine samples; important lifecycle events and spikes are durable sooner.
                now = time.monotonic()
                if event != 'frame' or (values.get('gap_ms') or 0) >= 50 or now-self.last_flush >= 1:
                    self.file.flush()
                    self.last_flush = now
                self.size += len(text.encode('utf-8'))
                if event == 'frame' and values.get('gap_ms') is not None:
                    self.frames.append(values['gap_ms'])
                    if values.get('display_gap_ms') is not None and values.get('dropped') is not True:
                        self.display_gaps.append(values['display_gap_ms'])
                    if values.get('gpu_active_ms') is not None:
                        self.gpu_samples.append(values['gpu_active_ms'])
                    if values.get('dropped') is not None:
                        self.drop_known += 1
                        self.dropped += int(values['dropped'])
                if event == 'rtt' and values.get('ms') is not None:
                    self.rtts.append(values['ms'])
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
            if self.file is not None:
                self.file.close()
                self.file = None
            frames, rtts = list(self.frames), list(self.rtts)
            displays, gpu = list(self.display_gaps), list(self.gpu_samples)
            dropped, known = self.dropped, self.drop_known
        summary = {'schema':2, 'mode':self.mode, 'frame_samples':len(frames),
                   'display_samples':len(displays), 'p99_display_gap_ms':percentile(displays,.99),
                   'max_display_gap_ms':max(displays,default=None),
                   'gpu_samples':len(gpu), 'p99_gpu_active_ms':percentile(gpu,.99),
                   'dropped_presentations':dropped if known else None,
                   'drop_known_samples':known, 'p95_frame_ms':percentile(frames,.95),
                   'max_frame_ms':max(frames,default=None),
                   'p99_frame_ms':percentile(frames,.99),
                   'presentation_gaps_over_50_ms':sum(x>50 for x in frames),
                   'presentation_gaps_over_33_3_ms':sum(x>33.3 for x in frames),
                   'rtt_samples':len(rtts), 'median_rtt_ms':percentile(rtts,.5),
                   'max_rtt_ms':max(rtts,default=None),
                   'p95_rtt_ms':percentile(rtts,.95),
                   'max_rtt_step_ms':max((abs(b-a) for a,b in zip(rtts,rtts[1:])),default=None),
                   'input_delay_frames':None, 'packet_loss_percent':None,
                   'truncated':self.truncated, 'write_error':self.failed,
                   'conclusion':'Observations only. No cause of online instability established automatically.'}
        self.path.with_suffix('.summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        return summary
