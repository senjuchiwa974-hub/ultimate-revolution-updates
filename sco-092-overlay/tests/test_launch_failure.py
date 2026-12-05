from pathlib import Path
from types import SimpleNamespace as N
import unittest
from unittest.mock import Mock,patch
from sco_launcher import Launcher


class LaunchFailureTests(unittest.TestCase):
    def test_failed_steam_request_restores_video_profile(self):
        app=N(busy=False,session_game=None,path=N(get=lambda:'NSUNSC.exe'),explicit_path=False,root_dir=Path('root'),sync=N(get=lambda:False),monitor=Mock(),status=Mock())
        with patch('sco_launcher.game_running', return_value=False), patch('sco_launcher.guard_game'), patch('sco_launcher.disable_koto_hud'), patch('sco_launcher.prepare_steam_launch',return_value=Path('NSUNSC.exe')), patch('sco_launcher.video_profile') as video, patch('sco_launcher.prepare_hud',return_value=False), patch('sco_launcher.os.startfile',create=True,side_effect=OSError('no Steam protocol')), patch('sco_launcher.messagebox.showerror'):
            Launcher.launch(app)
        self.assertEqual([call.args[2] for call in video.call_args_list],[True,False])
        app.monitor.start.assert_not_called()
