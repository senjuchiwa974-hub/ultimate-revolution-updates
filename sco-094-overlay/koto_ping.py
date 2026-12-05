"""Read the native 1v1 opponent RTT for the verified MasterV171 build."""
from pathlib import Path
import struct
import time

from probe_windows import WindowsReader
from sco_probe_manager import GAME_SHA256, sha


def opponent_rtt(read, base):
    def pointer(address):
        return struct.unpack('<Q', read(address, 8))[0]

    root = pointer(base + 0x21C29C0)
    if not root:
        return None
    participants, match = struct.unpack('<QQ', read(root + 0xF8, 16))
    if not participants or not match:
        return None
    side, _, local = struct.unpack('<iii', read(match + 0x1C, 12))
    if side not in (0, 1) or not 0 <= local <= 127:
        return None
    begin, end = struct.unpack('<QQ', read(match + 0xB0, 16))
    if not begin or not 8 <= end-begin <= 64 or (end-begin) % 8:
        return None
    matches = []
    for pair, in struct.iter_unpack('<Q', read(begin, end-begin)):
        if not pair:
            return None
        ids = struct.unpack('<bb', read(pair, 2))
        if ids[side] == local:
            matches.append(ids)
    if len(matches) != 1:
        return None
    ids = matches[0]
    if min(ids) < 0 or ids[0] == ids[1]:
        return None
    # GetNetQualityForPlayerSide scans the active prefix. Battle initialization
    # also examines reserved rows, which can retain values from a previous duel.
    capacity, count = struct.unpack('<II', read(participants + 0x28, 8))
    if not 1 <= count <= capacity <= 8:
        return None
    rows = read(participants + 0x168, (count-1)*72 + 24)
    peers = [struct.unpack_from('<i16xi', rows, index*72) for index in range(count)]
    values = [rtt for rtt,uid in peers if uid == ids[1-side]]
    if len(values) != 1 or values[0] <= 0:
        return None
    return match, participants, ids, side, values[0]


class MatchPing:
    def __init__(self):
        self.pid = self.reader = self.base = self.value = None
        self.next_read = 0
        self.measured_at = None

    def sample(self, pid):
        now = time.monotonic()
        if self.pid != pid:
            self.close()
            self.pid = pid
        if now < self.next_read:
            return self.value
        self.next_read = now + .25
        try:
            if self.reader is None:
                self.reader = WindowsReader()
                path = Path(self.reader.open(pid))
                if path.name.casefold() != 'nsunsc.exe' or sha(path) != GAME_SHA256:
                    self.close()
                    self.pid, self.next_read = pid, now + 60
                    return None
                self.base, _ = self.reader.module(pid)
            first = opponent_rtt(self.reader.read, self.base)
            self.value = first[-1] if first is not None and first == opponent_rtt(self.reader.read, self.base) else None
        except (ValueError, RuntimeError, OSError):
            self.close()
            self.pid, self.next_read = pid, now + 3
        self.measured_at = now
        return self.value

    def close(self):
        if self.reader is not None:
            self.reader.close()
        self.__init__()

class AsyncMatchPing:
    """The Windows memory reader belongs only to the background worker.

    UI polling is nonblocking. Results are scoped to a process and expire.
    No access or changes to the game are made when no PID is selected.
    """
    def __init__(self, reader_factory=MatchPing, interval=.25, stale_after=2):
        import threading
        self._threading = threading
        self._factory = reader_factory
        self._interval = interval
        self._stale_after = stale_after
        self._worker = None
        self._pid = None
        self._result = (None, None)
        self._lock = threading.Lock()

    def poll(self, pid):
        if pid != self._pid:
            self.close()
            if pid is not None:
                with self._lock:
                    self._pid = pid
                    stop = self._threading.Event()
                    self._worker = stop
                self._threading.Thread(target=self._run, args=(pid,stop), daemon=True).start()
        with self._lock:
            value, stamp = self._result
        if stamp is None or time.monotonic()-stamp >= self._stale_after:
            return None, None
        return value, stamp

    def _run(self, pid, stop):
        reader = self._factory()
        try:
            while not stop.is_set():
                try:
                    value = reader.sample(pid)
                    stamp = reader.measured_at
                except (OSError, ValueError, RuntimeError):
                    value, stamp = None, time.monotonic()
                with self._lock:
                    if self._worker is stop and not stop.is_set():
                        self._result = (value, stamp)
                stop.wait(self._interval)
        finally:
            reader.close()

    def close(self):
        with self._lock:
            if self._worker is not None:
                self._worker.set()
            self._worker = self._pid = None
            self._result = (None, None)
