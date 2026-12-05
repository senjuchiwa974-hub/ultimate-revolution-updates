import unittest
from unittest.mock import Mock, patch

from diagnostics import STEAM_URI
from sco_launcher import Launcher


class NativeLaunchTests(unittest.TestCase):
    def test_base_game_stops_overlay(self):
        app = Mock(spec=['busy', 'status', 'monitor', 'path', 'root_dir', 'explicit_path'])
        app.busy = False
        app.session_game = None
        app.root_dir = __import__("pathlib").Path(".")
        app.explicit_path = True
        with patch('sco_launcher.game_running', return_value=False), patch('sco_launcher.guard_game'), patch('sco_launcher.disable_koto_hud'), patch('sco_launcher.video_profile'), patch('sco_launcher.prepare_steam_launch'), patch('sco_launcher.os.startfile', create=True) as start:
            Launcher.launch_base(app)
        start.assert_called_once_with(STEAM_URI)
        app.monitor.close.assert_called_once_with()
        app.monitor.start.assert_not_called()

    def test_launch_uses_game_steam_uri_without_a_peer(self):
        app = Mock(spec=['busy', 'status', 'monitor', 'path', 'root_dir', 'explicit_path', 'sync'])
        app.busy = False
        app.session_game = None
        app.root_dir = __import__("pathlib").Path(".")
        app.explicit_path = True
        app.sync.get.return_value = False
        with patch('sco_launcher.game_running', return_value=False), patch('sco_launcher.guard_game'), patch('sco_launcher.prepare_hud') as hud, patch('sco_launcher.video_profile') as profile, patch('sco_launcher.prepare_steam_launch') as prepare, patch('sco_launcher.os.startfile', create=True) as start:
            Launcher.launch(app)
        hud.assert_called_once_with(prepare.return_value)
        profile.assert_called_once_with(prepare.return_value, app.root_dir/'user', True, False)
        prepare.assert_called_once_with(app.path.get(),explicit=True)
        start.assert_called_once_with(STEAM_URI)
        app.monitor.start.assert_called_once_with(prepare.return_value)
