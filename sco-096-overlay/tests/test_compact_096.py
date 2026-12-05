import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from koto_metrics import SessionLog, MetricSeries

class CompactTests(unittest.TestCase):
    def test_full_counts_retain_spikes_under_compaction(self):
        with tempfile.TemporaryDirectory() as d:
            with patch('koto_metrics.time.monotonic',return_value=100):
                log=SessionLog(d,compact=True)
                for _ in range(60000):
                    log.write('frame',gap_ms=16.67,dropped=False)
                for gap in (34,51,550,1250):
                    log.write('frame',gap_ms=gap)
                for n in range(3000):
                    log.rtt(n,26)
                log.rtt(3000,42)
                result=log.close()
            self.assertEqual(result['frame_samples'],60004)
            self.assertEqual(result['presentation_gaps_over_33_3_ms'],4)
            self.assertEqual(result['presentation_gaps_over_50_ms'],3)
            self.assertEqual(result['max_frame_ms'],1250)
            self.assertEqual(result['p95_frame_ms'],16.7)
            self.assertEqual(result['rtt_samples'],3001)
            self.assertEqual(result['max_rtt_step_ms'],16)
            self.assertLess(log.path.stat().st_size,2500)
            self.assertFalse(result['truncated'])
    def test_disk_cap_does_not_end_aggregate(self):
        with tempfile.TemporaryDirectory() as d:
            log=SessionLog(d,max_bytes=600,compact=True)
            for _ in range(1000):
                log.write('frame',gap_ms=60)
            result=log.close()
            self.assertTrue(result['truncated'])
            self.assertEqual(result['frame_samples'],1000)
            self.assertEqual(result['presentation_gaps_over_50_ms'],1000)
    def test_overflow_does_not_report_false_percentile(self):
        m=MetricSeries(True)
        m.add(1300)
        self.assertEqual(m.maximum,1300)
        self.assertIsNone(m.quantile(.99))

    def test_addon_identity_read_only(self):
        from koto_monitor import addon_provenance
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);game=root/'NSUNSC.exe';addon=root/'KotoHud.addon64';bundled=root/'bundled'
            bundled.write_bytes(b'expected')
            self.assertEqual(addon_provenance(game,bundled)['addon_state'],'absent')
            addon.write_bytes(b'unknown')
            self.assertEqual(addon_provenance(game,bundled)['addon_state'],'unverified')
            self.assertEqual(addon.read_bytes(),b'unknown')
            addon.write_bytes(b'expected')
            self.assertEqual(addon_provenance(game,bundled)['addon_state'],'bundled_match')
