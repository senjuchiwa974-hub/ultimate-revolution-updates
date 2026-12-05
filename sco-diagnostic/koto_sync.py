"""Experimental, read-only MasterV171 battle synchronization observer.

Offsets are established by static disassembly, not a live combat validation.
No writes, scanning, injection, network changes, or input-delay estimates.
"""
import struct
import time

SYNC_GLOBAL_RVA = 0x21C4FF0
MANAGER_GLOBAL_RVA = 0x21C29C0
VECTOR_VTABLE_RVA = 0x17765C8
RESEND_POOL_VTABLE_RVA = 0x1B7DA48
PROFILE = 'MasterV171-sync-static-v1'


def battle_sync(read, base):
    def pointer(address):
        return struct.unpack('<Q', read(address, 8))[0]

    manager = pointer(base + MANAGER_GLOBAL_RVA)
    sync = pointer(base + SYNC_GLOBAL_RVA)
    if not manager or not sync or manager % 8 or sync % 8:
        return None
    # Two independent subobject identities and two owner links prevent treating
    # arbitrary/reused memory as a battle object. Read only the fixed object.
    raw = read(sync, 0x280)
    q = lambda offset: struct.unpack_from('<Q', raw, offset)[0]
    i = lambda offset: struct.unpack_from('<i', raw, offset)[0]
    participants = pointer(manager + 0xF8)
    if (q(0x60) != base + VECTOR_VTABLE_RVA or
            q(0x128) != base + RESEND_POOL_VTABLE_RVA or
            q(0x100) != manager + 0x108 or
            not participants or q(0x108) != participants):
        return None
    if i(0) != 2 or i(0x264) != 2 or i(0x30) not in (0, 1):
        # Only the 1v1 battler path; spectator/multiplayer layouts are excluded.
        return None
    if i(0x4C) != 1 or i(0x124) != 0:
        return None  # not started, ending, or error state
    budget, margin, wait = i(0x2C), i(0x28), i(0x48)
    if not 2 <= budget <= 16 or not 0 <= margin <= 120 or not 0 <= wait <= 100000:
        return None
    if i(0x50) not in (0, 1) or i(0x260) not in (0, 1):
        return None
    confirmed, consumed = struct.unpack('<ii', read(manager + 0x108, 8))
    if min(confirmed, consumed, i(0x40)) < 0:
        return None
    # Recheck the same object and owner after reading. Mutable frame fields are
    # sampled twice: fail closed on concurrent changes, without pausing the game.
    again = read(sync, 0x280)
    offsets = [(0, 4), (0x28, 16), (0x40, 20), (0x60, 8),
               (0x100, 16), (0x124, 12), (0x260, 16)]
    if any(raw[o:o+n] != again[o:o+n] for o, n in offsets):
        return None
    if (pointer(base + SYNC_GLOBAL_RVA) != sync or
            pointer(base + MANAGER_GLOBAL_RVA) != manager or
            pointer(manager + 0xF8) != participants or
            read(manager + 0x108, 8) != struct.pack('<ii', confirmed, consumed)):
        return None
    return {
        'profile': PROFILE, 'validation': 'static_only',
        'network_budget_frames_candidate': budget,
        'extra_margin_frames_raw': margin,
        'capture_frame_candidate': i(0x40),
        'confirmed_frame_candidate': confirmed,
        'consumed_frame_candidate': consumed,
        'consecutive_wait_ticks_candidate': wait,
        'waiting_candidate': bool(i(0x50)),
        'special_state_raw': i(0x260),
        'initial_rtt_ms_candidate': i(0x26C),
        'resend_count': None, 'resend_request_count': None,
        'input_delay_frames': None, 'packet_loss_percent': None,
    }


class SyncObserver:
    """Share the existing hash-verified read handle; never open another process."""
    def __init__(self):
        self.value = None
        self.measured_at = None
        self.status = 'waiting_for_verified_process'

    def sample(self, ping):
        self.value = None
        self.measured_at = time.monotonic()
        if ping.reader is None or ping.base is None:
            self.status = 'waiting_for_verified_process'
            return None
        try:
            self.value = battle_sync(ping.reader.read, ping.base)
            self.status = 'experimental_sample' if self.value else 'no_valid_active_battle_snapshot'
        except (ValueError, RuntimeError, OSError, struct.error):
            self.status = 'snapshot_unavailable'
        return self.value


def sync_text(sample):
    if not sample:
        return 'Sync expérimentale : indisponible'
    return ('Sync expérimentale : budget %d f · attente %d ticks · %s' % (
        sample['network_budget_frames_candidate'],
        sample['consecutive_wait_ticks_candidate'],
        'en attente' if sample['waiting_candidate'] else 'avance'))
