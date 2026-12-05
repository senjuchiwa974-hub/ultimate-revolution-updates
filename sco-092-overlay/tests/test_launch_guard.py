from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from sco_launch_guard import guard_game, disable_koto_hud


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.game = Path(self.temp.name) / 'NSUNSC.exe'
        self.game.write_bytes(b'original')
        self.addon = self.game.with_name('KotoHud.addon64')

    def test_guard_original_remains_byte_identical(self):
        with patch('sco_launch_guard.ORIGINAL_SHA256', sha256(b'original').hexdigest()):
            self.assertEqual(guard_game(self.game, koto=True), sha256(b'original').hexdigest())
        self.assertEqual(self.game.read_bytes(), b'original')

    def test_unknown_version_base_only(self):
        self.assertTrue(guard_game(self.game))
        with self.assertRaises(ValueError):
            guard_game(self.game, koto=True)
        self.assertEqual(self.game.read_bytes(), b'original')

    def test_legacy_fix_rejected_without_writes(self):
        with patch('sco_launch_guard.OLD_DISK_FIX_SHA256', sha256(b'original').hexdigest()):
            with self.assertRaises(ValueError):
                guard_game(self.game)
        self.assertEqual(self.game.read_bytes(), b'original')

    def test_running_game_not_touched(self):
        self.addon.write_bytes(b'known')
        with self.assertRaises(RuntimeError):
            guard_game(self.game, running=lambda: True)
        with self.assertRaises(RuntimeError):
            disable_koto_hud(self.game, running=lambda: True)
        self.assertEqual(self.addon.read_bytes(), b'known')
        self.assertEqual(self.game.read_bytes(), b'original')

    def test_base_removes_owned_addon_only(self):
        self.addon.write_bytes(b'known')
        other = self.game.with_name('dxgi.dll')
        other.write_bytes(b'third-party')
        with patch('sco_launch_guard.OWNED_ADDON_SHA256', {sha256(b'known').hexdigest()}):
            self.assertTrue(disable_koto_hud(self.game))
            self.assertFalse(disable_koto_hud(self.game))
        self.assertFalse(self.addon.exists())
        self.assertEqual(other.read_bytes(), b'third-party')
        self.assertEqual(self.game.read_bytes(), b'original')

    def test_unknown_addon_kept(self):
        self.addon.write_bytes(b'unknown')
        with self.assertRaises(ValueError):
            disable_koto_hud(self.game)
        self.assertEqual(self.addon.read_bytes(), b'unknown')


if __name__ == '__main__':
    unittest.main()
