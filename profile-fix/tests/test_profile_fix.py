import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import profile_fix as fix


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/'NSUNSC.exe'
        self.profile=dict(fix.MANIFEST)
        self.profile.update(size=256,code_offset=32,pdata_offset=160)
        data=bytearray(256)
        data[32:71]=bytes.fromhex(self.profile['old_code_hex'])
        data[160:172]=bytes.fromhex(self.profile['old_pdata_hex'])
        self.original=bytes(data)
        data[32:71]=bytes.fromhex(self.profile['new_code_hex'])
        data[160:172]=bytes.fromhex(self.profile['new_pdata_hex'])
        self.corrected=bytes(data)
        self.orig_sha=hashlib.sha256(self.original).hexdigest()
        self.fixed_sha=hashlib.sha256(self.corrected).hexdigest()
        for name,value in [('MANIFEST',self.profile),('ORIGINAL_SHA256',self.orig_sha),('PATCHED_SHA256',self.fixed_sha)]:
            mock=patch.object(fix,name,value);mock.start();self.addCleanup(mock.stop)
        self.path.write_bytes(self.original)

    def test_round_trip_and_backup(self):
        result=fix.repair(self.path,running=lambda:False)
        self.assertTrue(result['changed'])
        self.assertEqual(self.path.read_bytes(),self.corrected)
        backup=self.path.with_name(self.path.name+fix.BACKUP_SUFFIX)
        self.assertEqual(backup.read_bytes(),self.original)
        result=fix.repair(self.path,restore=True,running=lambda:False)
        self.assertTrue(result['changed'])
        self.assertEqual(self.path.read_bytes(),self.original)
        self.assertEqual(backup.read_bytes(),self.original)

    def test_repeated_apply_or_restore_is_idempotent(self):
        self.assertFalse(fix.repair(self.path,restore=True,running=lambda:False)['changed'])
        fix.repair(self.path,running=lambda:False)
        self.assertFalse(fix.repair(self.path,running=lambda:False)['changed'])
        self.assertEqual(self.path.read_bytes(),self.corrected)

    def test_running_game_refuses_mutation(self):
        with self.assertRaises(RuntimeError):fix.repair(self.path,running=lambda:True)
        self.assertEqual(self.path.read_bytes(),self.original)
        self.assertEqual(len(list(self.path.parent.iterdir())),1)

    def test_unknown_game_or_changed_bytes_outside_patch_refused(self):
        data=bytearray(self.original);data[-1]=1;self.path.write_bytes(data)
        with self.assertRaises(ValueError):fix.repair(self.path,running=lambda:False)
        self.assertEqual(self.path.read_bytes(),data)
        self.assertEqual(len(list(self.path.parent.iterdir())),1)

    def test_existing_unrelated_backup_is_never_overwritten(self):
        backup=self.path.with_name(self.path.name+fix.BACKUP_SUFFIX);backup.write_bytes(b'other')
        with self.assertRaises(ValueError):fix.repair(self.path,running=lambda:False)
        self.assertEqual(backup.read_bytes(),b'other')
        self.assertEqual(self.path.read_bytes(),self.original)

    def test_race_game_start_keeps_original_and_backup(self):
        states=iter([False,True])
        with self.assertRaises(RuntimeError):fix.repair(self.path,running=lambda:next(states))
        self.assertEqual(self.path.read_bytes(),self.original)
        self.assertFalse(list(self.path.parent.glob('*.tmp')))
        self.assertFalse(list(self.path.parent.glob('*.lock')))

    def test_concurrent_file_change_is_not_overwritten(self):
        calls=0
        def running():
            nonlocal calls
            calls+=1
            if calls==2:self.path.write_bytes(b'external update')
            return False
        with self.assertRaises(RuntimeError):fix.repair(self.path,running=running)
        self.assertEqual(self.path.read_bytes(),b'external update')

    def test_atomic_replace_failure_preserves_original(self):
        with patch.object(fix.os,'replace',side_effect=PermissionError('locked')):
            with self.assertRaises(PermissionError):fix.repair(self.path,running=lambda:False)
        self.assertEqual(self.path.read_bytes(),self.original)
        self.assertFalse(list(self.path.parent.glob('*.tmp')))
        self.assertFalse(list(self.path.parent.glob('*.lock')))

    def test_lock_refuses_second_repair(self):
        lock=self.path.with_name(self.path.name+'.sco-profilefix.lock');lock.touch()
        with self.assertRaises(RuntimeError):fix.repair(self.path,running=lambda:False)
        self.assertTrue(lock.exists())
        self.assertEqual(self.path.read_bytes(),self.original)

    def test_unwind_end_matches_next_function_boundary(self):
        old=bytes.fromhex(fix.MANIFEST['old_pdata_hex'])
        new=bytes.fromhex(fix.MANIFEST['new_pdata_hex'])
        self.assertEqual(old[:4]+old[8:],new[:4]+new[8:])
        self.assertEqual(int.from_bytes(new[4:8],'little'),0x10bad40)
        self.assertEqual(len(bytes.fromhex(fix.MANIFEST['new_code_hex'])),39)


if __name__=='__main__':unittest.main()
