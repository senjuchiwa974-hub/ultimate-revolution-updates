import threading
import time
import unittest
from koto_ping import AsyncMatchPing
from koto_metrics import FrameWindow, SessionLog
from pathlib import Path
import tempfile


class AsyncPingTests(unittest.TestCase):
    def test_nonblocking_and_process_scoped_results(self):
        entered = threading.Event()
        release = threading.Event()
        closed = threading.Event()
        class Reader:
            measured_at = None
            def sample(self, pid):
                entered.set()
                release.wait(2)
                self.measured_at = time.monotonic()
                return pid
            def close(self):
                closed.set()
        ping = AsyncMatchPing(Reader, .01)
        self.addCleanup(ping.close)
        self.addCleanup(release.set)
        self.assertEqual(ping.poll(7), (None,None))
        self.assertTrue(entered.wait(1))
        self.assertEqual(ping.poll(7), (None,None))
        ping.close()
        release.set()
        self.assertTrue(closed.wait(1))
        self.assertEqual(ping.poll(None), (None,None))

    def test_completed_async_sample(self):
        class Reader:
            def sample(self,pid):
                self.measured_at=time.monotonic()
                return 29
            def close(self): pass
        ping=AsyncMatchPing(Reader,.005)
        self.addCleanup(ping.close)
        end=time.monotonic()+1
        while time.monotonic()<end and ping.poll(3)[0]!=29:
            time.sleep(.005)
        self.assertEqual(ping.poll(3)[0],29)
        self.assertEqual(ping.poll(None),(None,None))


class PerformanceTests(unittest.TestCase):
    def test_secondary_chain_not_misattributed(self):
        w=FrameWindow(.25)
        for i in range(12):
            self.assertIsNotNone(w.add(1,'game',i/60)) if i else w.add(1,'game',0)
        self.assertIsNone(w.add(1,'overlay',.19))
        self.assertIsNone(w.add(1,'overlay',.20))
        s=w.add(1,'game',.21)
        self.assertEqual(s['chain'],'game')
        self.assertGreater(s['latest_gap_ms'],20)

    def test_large_gap_forces_immediate_statistics(self):
        w=FrameWindow(.25)
        w.add(1,'game',0); w.add(1,'game',.01667)
        s=w.add(1,'game',.12)
        self.assertGreater(s['max_frame_ms'],100)

    def test_summary_retains_large_gap_counts_and_percentile(self):
        with tempfile.TemporaryDirectory() as d:
            log=SessionLog(Path(d))
            for x in (16.67,16.67,40,284): log.write('frame',gap_ms=x)
            log.rtt(1,29)
            summary=log.close()
            self.assertEqual(summary['p99_frame_ms'],284)
            self.assertEqual(summary['presentation_gaps_over_50_ms'],1)
            self.assertEqual(summary['p95_rtt_ms'],29)

class AuditModeTests(unittest.TestCase):
    def test_measurement_fields_missing_or_nonfinite(self):
        from koto_monitor import presentation_fields
        raw={'MsBetweenDisplayChange':'33.4','MsGPUActive':'nan','Dropped':'1','PresentMode':'Composed: Flip'}
        fields=presentation_fields(raw)
        self.assertEqual(fields['display_gap_ms'],33.4)
        self.assertIsNone(fields['gpu_active_ms'])
        self.assertTrue(fields['dropped'])
        self.assertIsNone(presentation_fields({})['dropped'])

    def test_display_statistics_do_not_include_dropped_frames(self):
        with tempfile.TemporaryDirectory() as d:
            log=SessionLog(d,mode='base')
            log.write('frame',gap_ms=16,display_gap_ms=0,dropped=True,gpu_active_ms=6)
            log.write('frame',gap_ms=16,display_gap_ms=33.4,dropped=False,gpu_active_ms=7)
            result=log.close()
            self.assertEqual(result['mode'],'base')
            self.assertEqual(result['display_samples'],1)
            self.assertEqual(result['p99_display_gap_ms'],33.4)
            self.assertEqual(result['dropped_presentations'],1)
            self.assertEqual(result['p99_gpu_active_ms'],7)

    def test_base_measurement_uses_passive_monitor(self):
        from sco_launcher import Launcher
        from types import SimpleNamespace as N
        from unittest.mock import Mock,patch
        app=N(busy=False,session_game=None,path=Mock(),root_dir=Path('root'),explicit_path=True,monitor=Mock(),status=Mock())
        game=Path('NSUNSC.exe')
        with patch('sco_launcher.game_running',return_value=False), patch('sco_launcher.prepare_steam_launch',return_value=game), patch('sco_launcher.guard_game'), patch('sco_launcher.video_profile'), patch('sco_launcher.disable_koto_hud') as disable, patch('sco_launcher.os.startfile',create=True):
            Launcher.launch_base(app,measure=True)
        disable.assert_called_once()
        app.monitor.start.assert_called_once_with(game,passive=True)
        self.assertEqual(app.session_game,game)
