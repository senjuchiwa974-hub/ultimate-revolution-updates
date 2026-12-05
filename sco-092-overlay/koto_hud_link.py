"""Versioned 64-byte IPC. The addon owns bytes 32..63, Python owns 0..31."""
import ctypes
import mmap
import struct

PAGE_SIZE = 64
PROTOCOL = 2
FREE_MOUSE = 1
BACKGROUND = 2
PROFILE_GUARD = 4
PROFILE_ARMED = 4
PROFILE_RECOVERED = 8
PROFILE_REFUSED = 16


class HudLink:
    def __init__(self, free_mouse=True, background=False):
        self.pid = self.page = None
        self.sequence = 0
        self.flags = (FREE_MOUSE if free_mouse else 0) | (BACKGROUND if background else 0)
        self.native_status = 0
        self.profile_recoveries = 0

    def update(self, pid, ping, input_delay=None):
        if pid != self.pid:
            self.close()
            self.page = mmap.mmap(-1, PAGE_SIZE, tagname=fr'Local\KotoHud_v2_{pid}')
            self.pid = pid
        now = ctypes.windll.kernel32.GetTickCount() & 0xffffffff
        self.sequence = (self.sequence + 2) & 0xfffffffe
        struct.pack_into('<I',self.page,4,self.sequence|1)
        struct.pack_into('<I',self.page,0,PROTOCOL)
        delay = input_delay if isinstance(input_delay,int) and 0 <= input_delay <= 120 else -1
        struct.pack_into('<IiiIII',self.page,8,now,ping if ping is not None else -1,delay,self.flags,0,0)
        struct.pack_into('<I',self.page,4,self.sequence)
        drawn,self.native_status = struct.unpack_from('<II',self.page,32)
        self.profile_recoveries = struct.unpack_from('<I', self.page, 60)[0]
        return drawn != 0 and ((now-drawn)&0xffffffff) < 1500

    def close(self):
        if self.page is not None:
            struct.pack_into('<I',self.page,8,0)
            struct.pack_into('<I',self.page,20,0)
            self.page.close()
        self.pid = self.page = None
        self.native_status = 0
        self.profile_recoveries = 0
