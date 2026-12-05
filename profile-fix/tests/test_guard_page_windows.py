"""Execute the exact repair bytes with the original stack-frame layout.

The unsafe baseline is executed in a child process expected to fault. The safe
version is tested at a real PAGE_NOACCESS boundary, without the game or Steam.
"""
import ctypes as C
import os
from pathlib import Path
import subprocess
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from profile_fix import MANIFEST


class RuntimeFunction(C.Structure):
    _fields_=[('begin',C.c_uint32),('end',C.c_uint32),('unwind',C.c_uint32)]


class Machine:
    def __init__(self,corrected=True):
        self.api=C.WinDLL('kernel32',use_last_error=True)
        self.api.VirtualAlloc.argtypes=[C.c_void_p,C.c_size_t,C.c_uint32,C.c_uint32]
        self.api.VirtualAlloc.restype=C.c_void_p
        self.api.VirtualProtect.argtypes=[C.c_void_p,C.c_size_t,C.c_uint32,C.POINTER(C.c_uint32)]
        self.api.VirtualProtect.restype=C.c_int
        self.api.VirtualFree.argtypes=[C.c_void_p,C.c_size_t,C.c_uint32]
        self.api.VirtualFree.restype=C.c_int
        self.api.GetCurrentProcess.restype=C.c_void_p
        self.api.FlushInstructionCache.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t]
        self.api.FlushInstructionCache.restype=C.c_int
        self.api.RtlAddFunctionTable.argtypes=[C.POINTER(RuntimeFunction),C.c_uint32,C.c_uint64]
        self.api.RtlAddFunctionTable.restype=C.c_int
        self.api.RtlDeleteFunctionTable.argtypes=[C.POINTER(RuntimeFunction)]
        self.api.RtlDeleteFunctionTable.restype=C.c_int
        self.page=4096
        # All Windows x64 base page sizes supported by this binary are 4 KiB.
        self.code=self.api.VirtualAlloc(None,self.page,0x3000,0x04)
        self.source=self.api.VirtualAlloc(None,self.page*2,0x3000,0x04)
        if not self.code or not self.source:raise C.WinError(C.get_last_error())
        old=C.c_uint32()
        if not self.api.VirtualProtect(self.source+self.page,self.page,0x01,C.byref(old)):
            raise C.WinError(C.get_last_error())
        # Original prologue (SAVE RBX/PUSH RDI/ALLOC 32), then supplied dest and
        # source. The repaired tail must restore exactly this frame and return.
        prefix=bytes.fromhex('48895c2408574883ec204889cf4889d0')
        tail=bytes.fromhex(MANIFEST['new_code_hex' if corrected else 'old_code_hex'])
        payload=prefix+tail
        C.memmove(self.code,payload,len(payload))
        # Original UNWIND_INFO: save RBX at final RSP+48, allocate 32, push RDI.
        # Without this a deliberate AV in generated non-leaf code cannot unwind
        # into ctypes' SEH handler and Windows correctly fail-fasts instead.
        unwind=bytes.fromhex('010a04000a3406000a320670')
        C.memmove(self.code+0x100,unwind,len(unwind))
        self.function_table=RuntimeFunction(0,len(payload),0x100)
        if not self.api.RtlAddFunctionTable(C.byref(self.function_table),1,self.code):
            raise C.WinError(C.get_last_error())
        if not self.api.VirtualProtect(self.code,self.page,0x20,C.byref(old)):
            raise C.WinError(C.get_last_error())
        self.api.FlushInstructionCache(self.api.GetCurrentProcess(),self.code,len(payload))
        self.function=C.WINFUNCTYPE(C.c_void_p,C.c_void_p,C.c_void_p)(self.code)

    def call(self,data):
        assert 1 <= len(data) <= 64
        address=self.source+self.page-len(data)
        C.memmove(address,data,len(data))
        output=C.create_string_buffer(b'\xCC'*35,35)
        returned=self.function(C.addressof(output)+1,address)
        return returned,address,output.raw

    def close(self):
        self.api.RtlDeleteFunctionTable(C.byref(self.function_table))
        self.api.VirtualFree(self.code,0,0x8000)
        self.api.VirtualFree(self.source,0,0x8000)


@unittest.skipUnless(os.name=='nt' and C.sizeof(C.c_void_p)==8,'Windows x64 machine-code guard-page tests')
class GuardPageTests(unittest.TestCase):
    def test_short_names_at_unreadable_page_boundary(self):
        machine=Machine()
        try:
            for size in range(1,33):
                with self.subTest(readable_bytes=size):
                    value=b'A'*(size-1)+b'\0'
                    returned,address,out=machine.call(value)
                    self.assertEqual(returned,address)
                    self.assertEqual(out[0],0xCC)
                    self.assertEqual(out[34],0xCC)
                    self.assertEqual(out[1:34],b'A'*(size-1)+b'\0'*(34-size))
        finally:machine.close()

    def test_thirty_two_nonzero_bytes_need_no_thirty_third_read(self):
        machine=Machine()
        try:
            returned,address,out=machine.call(b'B'*32)
            self.assertEqual(returned,address)
            self.assertEqual(out,b'\xCC'+b'B'*32+b'\0\xCC')
        finally:machine.close()

    def test_utf8_name_is_copied_and_zero_padded(self):
        machine=Machine()
        try:
            value='é忍者'.encode()+b'\0'
            _,_,out=machine.call(value)
            self.assertEqual(out[1:1+len(value)],value)
            self.assertEqual(out[1+len(value):34],b'\0'*(33-len(value)))
        finally:machine.close()

    def test_original_copy_reproduces_access_violation_in_child(self):
        result=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--unsafe-child'],
                              capture_output=True,timeout=20)
        self.assertEqual(result.returncode,73,
                         result.stdout.decode(errors='replace')+result.stderr.decode(errors='replace'))
        self.assertIn('access violation reading',result.stderr.decode(errors='replace').lower())


if __name__=='__main__':
    if '--unsafe-child' in sys.argv:
        C.windll.kernel32.SetErrorMode(0x8002)
        machine=Machine(corrected=False)
        try:
            machine.call(b'A'*29+b'\0')  # 30 readable bytes; old second load crosses.
        except OSError as error:
            sys.stderr.write(str(error))
            if 'access violation reading' in str(error).lower():
                sys.exit(73)  # ctypes catches the native read AV after valid unwind.
            raise
        finally:
            machine.close()
        sys.exit(7)  # Reaching here means the expected failure was not reproduced.
    unittest.main()
