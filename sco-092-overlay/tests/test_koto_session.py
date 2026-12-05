import unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import Mock, patch
from sco_launcher import Launcher


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.app=N(busy=False,session_game=Path('NSUNSC.exe'),session_seen=True,
                   session_deadline=0,root_dir=Path('launcher'),monitor=Mock(),status=Mock(),after=Mock())
        self.app.finish_session=lambda: Launcher.finish_session(self.app)
        self.app.watch_session=lambda: Launcher.watch_session(self.app)

    def test_normal_exit_restores_video_and_only_owned_addon(self):
        with patch('sco_launcher.game_running',return_value=False), \
             patch('sco_launcher.video_profile') as video, patch('sco_launcher.disable_koto_hud') as hud:
            Launcher.finish_session(self.app)
        self.app.monitor.close.assert_called_once_with()
        video.assert_called_once_with(Path('NSUNSC.exe'),Path('launcher/user'),False)
        hud.assert_called_once()
        self.assertIsNone(self.app.session_game)

    def test_running_session_not_cleaned(self):
        with patch('sco_launcher.game_running',return_value=True), patch('sco_launcher.video_profile') as video:
            with self.assertRaises(RuntimeError):
                Launcher.finish_session(self.app)
        video.assert_not_called()
        self.app.monitor.close.assert_not_called()
        self.assertIsNotNone(self.app.session_game)

    def test_watch_does_not_restore_during_startup(self):
        self.app.session_seen=False
        self.app.session_deadline=float('inf')
        with patch('sco_launcher.game_running',return_value=False), patch('sco_launcher.video_profile') as video:
            Launcher.watch_session(self.app)
        video.assert_not_called()
        self.app.after.assert_called_once()

    def test_mode_switch_during_startup_refused(self):
        self.app.session_seen=False
        self.app.session_deadline=float('inf')
        with patch('sco_launcher.messagebox.showerror') as error, patch('sco_launcher.prepare_steam_launch') as prepare:
            Launcher.launch_base(self.app)
            Launcher.launch(self.app)
        self.assertEqual(error.call_count,2)
        prepare.assert_not_called()


if __name__ == '__main__':
    unittest.main()
