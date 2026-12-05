"""Read the native 1v1 opponent RTT for the verified MasterV171 build."""
from pathlib import Path
import struct
import time

from probe_windows import WindowsReader
from sco_probe_manager import GAME_HASHES, sha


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
                if path.name.casefold() != 'nsunsc.exe' or sha(path) not in GAME_HASHES:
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
