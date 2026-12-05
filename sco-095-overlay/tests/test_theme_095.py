import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from koto_theme import find_artwork
from sco_launcher import Launcher

class ThemeTests(unittest.TestCase):
    def test_no_steam_artwork(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(find_artwork([directory]), {})
    def test_current_and_legacy_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=Path(directory)/'appcache'/'librarycache'
            (cache/'1020790').mkdir(parents=True)
            hero=cache/'1020790'/'library_hero.jpg';hero.write_bytes(b'hero')
            logo=cache/'1020790_logo.png';logo.write_bytes(b'logo')
            self.assertEqual(find_artwork([directory]),{'hero':hero,'logo':logo})
            self.assertEqual(hero.read_bytes(),b'hero')
            self.assertEqual(logo.read_bytes(),b'logo')
    def test_mode_dispatch(self):
        app=Mock()
        app.mode.get.return_value='base'
        Launcher.play_mode(app)
        app.launch_base.assert_called_once_with()
        app.launch.assert_not_called()
        app.mode.get.return_value='koto'
        Launcher.play_mode(app)
        app.launch.assert_called_once_with()
        app.launch_base.assert_called_once_with()
