import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock

from koto_sync import battle_sync, SyncObserver, sync_text
from koto_metrics import SessionLog
from network_report import analyze_session, readable_report


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.base = 0x140000000
        self.manager = 0x200000000
        self.sync = 0x300000000
        self.participants = 0x400000000
        self.memory = {}
        self.put(self.base+0x21C4FF0,'Q',self.sync)
        self.put(self.base+0x21C29C0,'Q',self.manager)
        self.put(self.manager+0xF8,'Q',self.participants)
        self.put(self.manager+0x108,'ii',115,110)
        raw = bytearray(0x280)
        self.memory[self.sync] = raw
        for offset,fmt,value in [(0,'i',2),(0x28,'i',0),(0x2C,'i',6),
                (0x30,'i',0),(0x40,'i',116),(0x48,'i',3),(0x4C,'i',1),
                (0x50,'i',1),(0x60,'Q',self.base+0x17765C8),
                (0x100,'Q',self.manager+0x108),(0x108,'Q',self.participants),
                (0x124,'i',0),(0x128,'Q',self.base+0x1B7DA48),
                (0x264,'i',2),(0x26C,'i',50)]:
            struct.pack_into('<'+fmt,raw,offset,value)

    def put(self,address,fmt,*values):
        self.memory[address] = struct.pack('<'+fmt,*values)

    def read(self,address,size):
        value = bytes(self.memory[address])
        if len(value) != size:
            raise OSError('bad size')
        return value

    def test_reads_only_matching_owner_and_valid_battle(self):
        value = battle_sync(self.read,self.base)
        self.assertEqual(value['network_budget_frames_candidate'],6)
        self.assertEqual(value['consecutive_wait_ticks_candidate'],3)
        self.assertIsNone(value['input_delay_frames'])
        self.assertIsNone(value['resend_count'])
        self.assertIn('expérimentale',sync_text(value))

    def test_rejects_reused_pointer_spectator_and_invalid_states(self):
        raw = self.memory[self.sync]
        for offset,fmt,bad in [(0x60,'Q',self.base),(0x128,'Q',self.base),
                (0x100,'Q',self.manager),(0x108,'Q',0),
                (0x30,'i',-1),(0x264,'i',4),(0x2C,'i',99),
                (0x4C,'i',0),(0x124,'i',1),(0x48,'i',-1)]:
            old = bytes(raw)
            struct.pack_into('<'+fmt,raw,offset,bad)
            self.assertIsNone(battle_sync(self.read,self.base),hex(offset))
            raw[:] = old

    def test_rejects_torn_snapshot_or_changed_owner(self):
        original = self.read
        calls = 0
        def changed(address,size):
            nonlocal calls
            result = original(address,size)
            if address == self.sync:
                calls += 1
                if calls == 2:
                    result = bytearray(result)
                    struct.pack_into('<i',result,0x40,117)
                    return bytes(result)
            return result
        self.assertIsNone(battle_sync(changed,self.base))

    def test_missing_handle_or_failed_read_never_reuses_old_sample(self):
        observer = SyncObserver()
        ping = Mock(reader=Mock(read=self.read),base=self.base)
        self.assertIsNotNone(observer.sample(ping))
        ping.reader.read = Mock(side_effect=OSError('closed'))
        self.assertIsNone(observer.sample(ping))
        ping.reader = None
        self.assertIsNone(observer.sample(ping))
        self.assertEqual(observer.status,'waiting_for_verified_process')


class ReportTests(unittest.TestCase):
    def test_separates_focus_and_never_invents_missing_network_metrics(self):
        with tempfile.TemporaryDirectory() as d:
            log = SessionLog(d)
            log.write('frame',gap_ms=17,foreground=True)
            log.write('frame',gap_ms=200,foreground=False)
            log.rtt(1,20);log.rtt(2,None);log.rtt(3,120)
            summary = log.close()
            self.assertEqual(log.close(),summary)
            log.write('frame',gap_ms=999,foreground=True)
            report = analyze_session(log.path)
            self.assertEqual(report['frames']['foreground']['max_ms'],17)
            self.assertEqual(report['frames']['background']['max_ms'],200)
            self.assertIsNone(report['rtt']['max_adjacent_step_ms'])
            self.assertIsNone(report['packet_loss_percent'])
            self.assertIsNone(report['input_delay_frames'])
            self.assertIsNone(report['resend_count'])
            self.assertIn('cause réseau ou graphique non démontrée',readable_report(report))

    def test_summary_retains_sync_samples_without_counting_them_as_total_stalls(self):
        case=SyncTests();case.setUp()
        sample=battle_sync(case.read,case.base)
        with tempfile.TemporaryDirectory() as d:
            log=SessionLog(d)
            log.write('sync',sample=sample)
            log.write('sync',sample=None)
            summary=log.close()
            self.assertEqual(summary['sync_wait_samples'],1)
            report=analyze_session(log.path)
            self.assertEqual(report['sync']['unavailable_samples'],1)
            self.assertEqual(report['sync']['max_consecutive_wait_ticks_candidate'],3)
            self.assertEqual(report['sync']['network_budget_frames_candidates'],[6])

    def test_incomplete_or_invalid_records_do_not_break_report(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'session.jsonl'
            path.write_text('[]\n{"event":"logging_limit"}\n{"event":"sync","sample":{"validation":"static_only"}}\n{"broken":',encoding='utf-8')
            report=analyze_session(path)
            self.assertEqual(report['invalid_records'],3)
            self.assertTrue(report['truncated'])

    def test_flush_is_batched_and_close_preserves_tail(self):
        with tempfile.TemporaryDirectory() as d:
            log=SessionLog(d)
            real=log.file
            log.file=Mock(wraps=real)
            for i in range(120):log.write('frame',gap_ms=17)
            self.assertEqual(log.file.flush.call_count,0)
            log.last_flush-=2
            log.write('frame',gap_ms=40)
            self.assertEqual(log.file.flush.call_count,1)
            log.close()
            rows=[json.loads(line) for line in log.path.read_text().splitlines()]
            self.assertEqual(rows[-1]['gap_ms'],40)
            self.assertEqual(len(rows),122)


if __name__ == '__main__':
    unittest.main()
