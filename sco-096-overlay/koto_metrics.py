"""Presentation and RTT observations; no inferred engine input delay."""
from collections import Counter, deque
import json
import math
from pathlib import Path
import threading
import time
from datetime import datetime, timezone


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] if ordered else None


class MetricSeries:
    """Exact counts/maxima; bounded 0.1 ms histogram for compact sessions."""
    def __init__(self, compact):
        self.compact=compact
        self.values=[] if not compact else None
        self.bins=Counter() if compact else None
        self.count=0
        self.maximum=None
        self.over33=0
        self.over50=0
    def add(self, value):
        if not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
            return
        self.count+=1
        self.maximum=value if self.maximum is None else max(self.maximum,value)
        self.over33+=int(value>33.3)
        self.over50+=int(value>50)
        if self.compact:
            self.bins[min(10000,round(value*10))]+=1
        else:
            self.values.append(value)
    def quantile(self,fraction):
        if not self.count:return None
        if not self.compact:return percentile(self.values,fraction)
        goal=max(1,math.ceil(self.count*fraction))
        total=0
        for key,n in sorted(self.bins.items()):
            total+=n
            if total>=goal:
                return key/10 if key<10000 else None
        return None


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
    def __init__(self, directory, max_bytes=20*1024*1024, *, mode='koto', compact=False):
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
        self.compact=compact
        self.frames=MetricSeries(compact)
        self.display_gaps=MetricSeries(compact)
        self.gpu_samples=MetricSeries(compact)
        self.last_frame_log=-math.inf
        self.last_rtt_log=-math.inf
        self.last_logged_rtt=object()
        self.dropped = 0
        self.drop_known = 0
        self.mode = mode
        self.rtts=MetricSeries(compact)
        self.previous_rtt=None
        self.max_rtt_step=None
        self.last_rtt_time = None
        self.truncated = False
        self.write('session', schema=3 if compact else 2, mode=mode, compact=compact, utc=datetime.now(timezone.utc).isoformat(),
                   frame_source='PresentMon/presentations',
                   rtt_source='MasterV171 memory reader; field semantics require in-game validation',
                   input_delay_frames=None, packet_loss_percent=None,
                   warning='RTT is not input delay; presentation gaps do not identify their cause.')

    def write(self, event, **values):
        with self.lock:
            if self.file is None or (self.truncated and not self.compact):
                return
            now=time.monotonic()
            # Aggregate every sample, even when routine rows are omitted or the disk
            # limit is reached. Keep focus, guard events, and gaps above 33.3 ms.
            if event=='frame' and values.get('gap_ms') is not None:
                self.frames.add(values['gap_ms'])
                if values.get('display_gap_ms') is not None and values.get('dropped') is not True:
                    self.display_gaps.add(values['display_gap_ms'])
                if values.get('gpu_active_ms') is not None:
                    self.gpu_samples.add(values['gpu_active_ms'])
                if values.get('dropped') is not None:
                    self.drop_known+=1
                    self.dropped+=int(values['dropped'])
                if self.compact and (values['gap_ms']<=33.3 and
                     (values.get('display_gap_ms') or 0)<=33.3 and
                     values.get('dropped') is not True and now-self.last_frame_log<1):
                    return
                self.last_frame_log=now
            if event=='rtt':
                value=values.get('ms')
                if value is not None:
                    self.rtts.add(value)
                    if self.previous_rtt is not None:
                        step=abs(value-self.previous_rtt)
                        self.max_rtt_step=step if self.max_rtt_step is None else max(self.max_rtt_step,step)
                    self.previous_rtt=value
                else:
                    self.previous_rtt=None
                if self.compact and value==self.last_logged_rtt and now-self.last_rtt_log<2:
                    return
                self.last_logged_rtt=value
                self.last_rtt_log=now
            if self.truncated:return
            item={'event':event,'elapsed_ms':round((now-self.start)*1000,3),**values}
            text=json.dumps(item,ensure_ascii=False,allow_nan=False)+'\n'
            if self.size+len(text.encode('utf-8'))>self.max_bytes:
                text=json.dumps({'event':'logging_limit','limit_bytes':self.max_bytes})+'\n'
                self.truncated=True
            try:
                self.file.write(text)
                if event!='frame' or (values.get('gap_ms') or 0)>=50 or now-self.last_flush>=1:
                    self.file.flush()
                    self.last_flush=now
                self.size+=len(text.encode('utf-8'))
            except OSError as error:
                self.failed=str(error)
                self.file.close()
                self.file=None

    def rtt(self, measured_at, value, **details):
        if measured_at is not None and measured_at != self.last_rtt_time:
            self.last_rtt_time = measured_at
            self.write('rtt', ms=value, **details)

    def close(self):
        with self.lock:
            if self.file is not None:
                self.file.close()
                self.file = None
            frames, rtts = self.frames, self.rtts
            displays, gpu = self.display_gaps, self.gpu_samples
            dropped, known = self.dropped, self.drop_known
        summary = {'schema':3 if self.compact else 2, 'mode':self.mode, 'frame_samples':frames.count,
                   'percentile_resolution_ms':.1 if self.compact else None,
                   'percentile_overflow_ms':1000 if self.compact else None,
                   'display_samples':displays.count, 'p99_display_gap_ms':displays.quantile(.99),
                   'max_display_gap_ms':displays.maximum,
                   'gpu_samples':gpu.count, 'p99_gpu_active_ms':gpu.quantile(.99),
                   'dropped_presentations':dropped if known else None,
                   'drop_known_samples':known, 'p95_frame_ms':frames.quantile(.95),
                   'max_frame_ms':frames.maximum,
                   'p99_frame_ms':frames.quantile(.99),
                   'presentation_gaps_over_50_ms':frames.over50,
                   'presentation_gaps_over_33_3_ms':frames.over33,
                   'rtt_samples':rtts.count, 'median_rtt_ms':rtts.quantile(.5),
                   'max_rtt_ms':rtts.maximum,
                   'p95_rtt_ms':rtts.quantile(.95),
                   'max_rtt_step_ms':self.max_rtt_step,
                   'input_delay_frames':None, 'packet_loss_percent':None,
                   'truncated':self.truncated, 'write_error':self.failed,
                   'conclusion':'Observations only. No cause of online instability established automatically.'}
        self.path.with_suffix('.summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        return summary
