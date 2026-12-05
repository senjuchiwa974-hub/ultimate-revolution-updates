import ctypes
import mmap
import os
import struct
import unittest

from koto_hud_link import HudLink, PROFILE_GUARD, PROFILE_ARMED, PROFILE_RECOVERED


@unittest.skipUnless(os.name == 'nt', 'Windows shared memory')
class HudLinkTests(unittest.TestCase):
    def test_draw_acknowledgement_and_close(self):
        link = HudLink()
        self.addCleanup(link.close)
        pid = os.getpid()
        link.flags |= PROFILE_GUARD
        self.assertFalse(link.update(pid, None))
        with mmap.mmap(-1, 64, tagname=fr'Local\KotoHud_v2_{pid}') as renderer:
            self.assertEqual(struct.unpack_from('<i', renderer,12)[0], -1)
            now = ctypes.windll.kernel32.GetTickCount() & 0xffffffff
            struct.pack_into('<I', renderer, 32, now)
            struct.pack_into('<I',renderer,36,PROFILE_ARMED | PROFILE_RECOVERED)
            struct.pack_into('<I',renderer,60,2)
            self.assertTrue(link.update(pid, 29))
            self.assertEqual(link.native_status,PROFILE_ARMED | PROFILE_RECOVERED)
            self.assertEqual(link.profile_recoveries,2)
            self.assertTrue(struct.unpack_from('<I',renderer,20)[0] & PROFILE_GUARD)
            self.assertEqual(struct.unpack_from('<i', renderer,12)[0], 29)
            link.close()
            self.assertEqual(struct.unpack_from('<I', renderer,8)[0], 0)
