#pragma once
// Behavioral compatibility guard scoped to one verified Connections build.
// No game code pages, executable files, or unwind tables are changed.
#include <windows.h>
#include <atomic>
#include <cstdint>
#include <cstring>

namespace profile_guard {
// Existing binary layout established by the reproducible crash investigation.
constexpr std::uintptr_t tail_rva = 0x10BAD19;
constexpr std::uintptr_t first_read = 0x10BAD1E;
constexpr std::uintptr_t second_read = 0x10BAD24;
constexpr std::uintptr_t epilogue = 0x10BAD30;
constexpr unsigned char original_tail[] = {
    0x48,0x8b,0x5c,0x24,0x30,0x0f,0x10,0x00,0x0f,0x11,0x07,
    0x0f,0x10,0x48,0x10,0x0f,0x11,0x4f,0x10,0xc6,0x47,0x20,0x00,
    0x48,0x83,0xc4,0x20,0x5f,0xc3
};

// Only touch bytes up to the terminator, and only commit a fully prepared name.
// A genuinely invalid pointer or unterminated inaccessible string is rejected.
inline bool bounded_name(const char* source, char* output) noexcept {
    if (!source || !output) return false;
    char staged[33] = {};
    __try {
        for (unsigned i = 0; i < 32; ++i) {
            const auto c = reinterpret_cast<const volatile unsigned char*>(source)[i];
            staged[i] = static_cast<char>(c);
            if (!c) break;
        }
        // The caller's existing destination contract is 33 bytes.
        std::memcpy(output, staged, sizeof(staged));
    } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
        return false;
    }
    return true;
}

struct FaultSite {
    std::uintptr_t address;
    unsigned offset;
};
// Match an actual read fault at one of the two fixed-size profile reads, not
// arbitrary access violations, writes, malformed exception records or addresses.
inline bool matching_read(const EXCEPTION_RECORD& record, std::uintptr_t base,
                          std::uintptr_t ip, std::uintptr_t source) noexcept {
    if (!base || !source || record.ExceptionCode != EXCEPTION_ACCESS_VIOLATION ||
        record.NumberParameters < 2 || record.ExceptionInformation[0] != 0 ||
        reinterpret_cast<std::uintptr_t>(record.ExceptionAddress) != ip ||
        source > UINTPTR_MAX - 31) return false;
    unsigned offset = 0;
    if (ip == base + first_read) offset = 0;
    else if (ip == base + second_read) offset = 16;
    else return false;
    const auto fault = static_cast<std::uintptr_t>(record.ExceptionInformation[1]);
    return fault >= source + offset && fault <= source + offset + 15;
}

inline bool matching_build(std::uintptr_t base) noexcept {
    if (!base) return false;
    __try {
        const auto dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
        if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew < 0 || dos->e_lfanew > 65536) return false;
        const auto nt = reinterpret_cast<const IMAGE_NT_HEADERS64*>(base + dos->e_lfanew);
        if (nt->Signature != IMAGE_NT_SIGNATURE || nt->FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64 ||
            nt->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC ||
            nt->OptionalHeader.SizeOfImage <= tail_rva + sizeof(original_tail)) return false;
        return std::memcmp(reinterpret_cast<const void*>(base + tail_rva), original_tail, sizeof(original_tail)) == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

inline std::atomic<std::uintptr_t> image_base{0};
inline std::atomic<DWORD> heartbeat{0};
inline std::atomic<DWORD> recovered{0};
inline PVOID handler_handle = nullptr;
inline bool refused = false;

inline LONG CALLBACK recover(EXCEPTION_POINTERS* info) noexcept {
    const DWORD stamp = heartbeat.load(std::memory_order_acquire);
    if (!stamp || GetTickCount() - stamp > 2000 || !info || !info->ExceptionRecord || !info->ContextRecord)
        return EXCEPTION_CONTINUE_SEARCH;
    auto* context = info->ContextRecord;
    const auto base = image_base.load(std::memory_order_acquire);
    if (!matching_read(*info->ExceptionRecord, base, context->Rip, context->Rax) || !matching_build(base))
        return EXCEPTION_CONTINUE_SEARCH;
    // The original function has already restored RBX, while the original
    // epilogue restores RDI/RSP and returns without changing the return value.
    if (!bounded_name(reinterpret_cast<const char*>(context->Rax), reinterpret_cast<char*>(context->Rdi)))
        return EXCEPTION_CONTINUE_SEARCH;
    context->Rip = base + epilogue;
    recovered.fetch_add(1, std::memory_order_relaxed);
    return EXCEPTION_CONTINUE_EXECUTION;
}

inline void update(bool requested, DWORD now) noexcept {
    if (!requested) { heartbeat.store(0, std::memory_order_release); return; }
    if (!handler_handle && !refused) {
        const auto base = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
        if (!matching_build(base)) { refused = true; return; }
        image_base.store(base, std::memory_order_release);
        handler_handle = AddVectoredExceptionHandler(1, recover);
        if (!handler_handle) { refused = true; return; }
    }
    if (handler_handle) heartbeat.store(now ? now : 1, std::memory_order_release);
}
inline DWORD status() noexcept {
    if (refused) return 16;
    const DWORD stamp = heartbeat.load(std::memory_order_acquire);
    if (!stamp || GetTickCount()-stamp > 2000 || !handler_handle) return 0;
    return 4 | (recovered.load(std::memory_order_relaxed) ? 8 : 0);
}
inline void stop() noexcept {
    heartbeat.store(0, std::memory_order_release);
    if (handler_handle) { RemoveVectoredExceptionHandler(handler_handle); handler_handle = nullptr; }
    image_base.store(0, std::memory_order_release);
}
}
