#include <windows.h>
#include "profile_guard.hpp"
#include <cassert>
#include <cstring>
#include <iostream>

int main() {
    SYSTEM_INFO info{}; GetSystemInfo(&info);
    const auto page = info.dwPageSize;
    auto* mem = static_cast<char*>(VirtualAlloc(nullptr, page * 2, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    assert(mem); DWORD old = 0;
    assert(VirtualProtect(mem + page, page, PAGE_NOACCESS, &old));
    // All legal terminator positions directly before an unreadable page.
    for (unsigned size = 1; size <= 32; ++size) {
        char* src = mem + page - size;
        std::memset(src, 'x', size - 1); src[size-1] = 0;
        char dest[35]; std::memset(dest, 0x7f, sizeof(dest));
        assert(profile_guard::bounded_name(src, dest + 1));
        assert(dest[0] == 0x7f && dest[34] == 0x7f);
        for (unsigned i=0;i<33;++i) assert(dest[i+1] == (i < size-1 ? 'x' : 0));
    }
    char* unterminated = mem + page - 15;
    std::memset(unterminated, 'x', 15);
    char output[33]; std::memset(output, 'z', sizeof(output));
    assert(!profile_guard::bounded_name(unterminated, output));
    for (auto c : output) assert(c == 'z');
    assert(!profile_guard::bounded_name(mem + page, output));
    assert(!profile_guard::bounded_name(nullptr, output));
    char* max = mem + page - 32; std::memset(max, 'y', 32);
    assert(profile_guard::bounded_name(max, output));
    assert(output[32] == 0 && output[31] == 'y');
    const char unicode[] = "\xc3\xa9\xe5\xbf\x8d\0";
    assert(profile_guard::bounded_name(unicode, output));
    assert(!std::memcmp(output, unicode, 6));
    assert(!profile_guard::bounded_name(unicode, mem + page));
    // Simulate the exact exception context against a non-executable synthetic
    // PE image. No game file, live process, or executable memory is involved.
    const auto image_size = profile_guard::tail_rva + 4096;
    auto* image = static_cast<unsigned char*>(VirtualAlloc(nullptr, image_size, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    assert(image);
    auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(image);
    dos->e_magic = IMAGE_DOS_SIGNATURE; dos->e_lfanew = 128;
    auto* nt = reinterpret_cast<IMAGE_NT_HEADERS64*>(image + 128);
    nt->Signature = IMAGE_NT_SIGNATURE; nt->FileHeader.Machine = IMAGE_FILE_MACHINE_AMD64;
    nt->OptionalHeader.Magic = IMAGE_NT_OPTIONAL_HDR64_MAGIC;
    nt->OptionalHeader.SizeOfImage = static_cast<DWORD>(image_size);
    std::memcpy(image + profile_guard::tail_rva, profile_guard::original_tail, sizeof(profile_guard::original_tail));
    const auto image_addr = reinterpret_cast<std::uintptr_t>(image);
    assert(profile_guard::matching_build(image_addr));
    profile_guard::image_base.store(image_addr);
    profile_guard::heartbeat.store(GetTickCount());
    char* shortname = mem + page - 20;
    std::memset(shortname, 'n', 19); shortname[19] = 0;
    CONTEXT context{}; context.Rip = image_addr + profile_guard::second_read;
    context.Rax = reinterpret_cast<DWORD64>(shortname);
    context.Rdi = reinterpret_cast<DWORD64>(output);
    EXCEPTION_RECORD exception{}; exception.ExceptionCode = EXCEPTION_ACCESS_VIOLATION;
    exception.NumberParameters=2; exception.ExceptionAddress=reinterpret_cast<void*>(context.Rip);
    exception.ExceptionInformation[0]=0;
    exception.ExceptionInformation[1]=reinterpret_cast<ULONG_PTR>(mem+page);
    EXCEPTION_POINTERS pointers{&exception,&context};
    assert(profile_guard::recover(&pointers) == EXCEPTION_CONTINUE_EXECUTION);
    assert(context.Rip == image_addr + profile_guard::epilogue);
    assert(context.Rax == reinterpret_cast<DWORD64>(shortname));
    assert(profile_guard::recovered.load() == 1);
    for (unsigned i=0;i<33;++i) assert(output[i] == (i<19 ? 'n' : 0));
    context.Rip = image_addr + profile_guard::second_read;
    profile_guard::heartbeat.store(0);
    assert(profile_guard::recover(&pointers) == EXCEPTION_CONTINUE_SEARCH);
    profile_guard::heartbeat.store(GetTickCount());
    image[profile_guard::tail_rva] ^= 1;
    assert(profile_guard::recover(&pointers) == EXCEPTION_CONTINUE_SEARCH);
    profile_guard::stop();
    assert(VirtualFree(image, 0, MEM_RELEASE));
    assert(VirtualFree(mem, 0, MEM_RELEASE));
    // The same recovery gate rejects unrelated reads, writes and invalid ranges.
    EXCEPTION_RECORD rec{}; rec.ExceptionCode = EXCEPTION_ACCESS_VIOLATION; rec.NumberParameters = 2;
    const std::uintptr_t base=0x100000, ptr=0x200000;
    rec.ExceptionAddress = reinterpret_cast<void*>(base + profile_guard::first_read);
    rec.ExceptionInformation[0] = 0; rec.ExceptionInformation[1] = ptr + 15;
    assert(profile_guard::matching_read(rec, base, base + profile_guard::first_read, ptr));
    rec.ExceptionAddress = reinterpret_cast<void*>(base + profile_guard::second_read);
    rec.ExceptionInformation[1] = ptr + 31;
    assert(profile_guard::matching_read(rec, base, base + profile_guard::second_read, ptr));
    rec.ExceptionInformation[0] = 1;
    assert(!profile_guard::matching_read(rec, base, base + profile_guard::second_read, ptr));
    rec.ExceptionInformation[0] = 0; rec.ExceptionInformation[1] = ptr + 32;
    assert(!profile_guard::matching_read(rec, base, base + profile_guard::second_read, ptr));
    assert(!profile_guard::matching_read(rec, base, base + profile_guard::epilogue, ptr));
    assert(!profile_guard::matching_build(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr))));
    // Own test executable has no matching game code, so the guard never arms.
    profile_guard::update(true, GetTickCount()); assert(profile_guard::status()==16);
    profile_guard::stop();
    std::cout << "profile guard: safe boundary, UTF-8, invalid pointer and scope tests passed\n";
}
