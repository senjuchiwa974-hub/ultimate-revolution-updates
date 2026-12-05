#include <windows.h>
#include <xinput.h>
#define ImTextureID ImU64
#include <imgui.h>
#include "sdk/reshade.hpp"
#include <cwchar>
#include <cstring>
#include <atomic>
#include <cstddef>
#include "profile_guard.hpp"

extern "C" __declspec(dllexport) const char *NAME = "SCO KOTO HUD v2";
extern "C" __declspec(dllexport) const char *DESCRIPTION = "Mesures de presentation, RTT et options de focus";
namespace {
struct Link {
    DWORD version, sequence, updated; LONG ping, delay; DWORD flags, reserved0, reserved1;
    DWORD drawn, status; unsigned long long presents; float frame_ms, fps; DWORD native_updated, reserved2;
};
static_assert(sizeof(Link)==64 && offsetof(Link,drawn)==32);
HANDLE mapping=nullptr; volatile Link* link=nullptr;
DWORD last_open=0; HWND window=nullptr; WNDPROC previous_proc=nullptr;
unsigned long long frame=0, sample_frame=0; LARGE_INTEGER sample_time{},frequency{};
double mean_ms=0; DWORD previous_flags=0;
std::atomic<LONG> measured_delay{-1}; std::atomic<DWORD> measured_at{0};

DWORD options() {
    if (!link || link->version!=2 || !link->updated || GetTickCount()-link->updated>2000) return 0;
    DWORD before=link->sequence; if(before&1) return 0;
    DWORD value=link->flags; MemoryBarrier();
    return before==link->sequence?value:0;
}
bool foreground() { DWORD pid=0; GetWindowThreadProcessId(GetForegroundWindow(),&pid); return pid==GetCurrentProcessId(); }
bool quiet() { return (options()&2) && !foreground(); }
BOOL WINAPI free_clip(const RECT *rect) { if(options()&1) rect=nullptr; return ClipCursor(rect); }
SHORT WINAPI quiet_key(int key) { return quiet()?0:GetKeyState(key); }
SHORT WINAPI quiet_async(int key) { return quiet()?0:GetAsyncKeyState(key); }
BOOL WINAPI quiet_keyboard(PBYTE keys) { if(quiet()) { if(keys) std::memset(keys,0,256); return keys!=nullptr; } return GetKeyboardState(keys); }
HWND WINAPI active_window() { return (options()&2) && window?window:GetActiveWindow(); }
using XState=DWORD(WINAPI*)(DWORD,XINPUT_STATE*); XState original_xinput=nullptr;
DWORD WINAPI quiet_xinput(DWORD id,XINPUT_STATE* state) {
    if(quiet() && state) { std::memset(state,0,sizeof(*state)); return ERROR_SUCCESS; }
    return original_xinput?original_xinput(id,state):ERROR_DEVICE_NOT_CONNECTED;
}
struct Patch { void **slot; void *before; void *after; } patches[8]{};
size_t patch_count=0;
bool exchange(void **slot,void *value) {
    DWORD old; if(!VirtualProtect(slot,sizeof(void*),PAGE_READWRITE,&old)) return false;
    InterlockedExchangePointer(reinterpret_cast<void* volatile*>(slot),value);
    DWORD ignored; VirtualProtect(slot,sizeof(void*),old,&ignored); return true;
}
void hook_imports() {
    auto base=reinterpret_cast<unsigned char*>(GetModuleHandleW(nullptr));
    auto dos=reinterpret_cast<IMAGE_DOS_HEADER*>(base);
    auto nt=reinterpret_cast<IMAGE_NT_HEADERS64*>(base+dos->e_lfanew);
    auto directory=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if(!directory.VirtualAddress) return;
    auto desc=reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(base+directory.VirtualAddress);
    for(;desc->Name;++desc) {
        if(!desc->OriginalFirstThunk) continue;
        auto names=reinterpret_cast<IMAGE_THUNK_DATA64*>(base+desc->OriginalFirstThunk);
        auto addresses=reinterpret_cast<IMAGE_THUNK_DATA64*>(base+desc->FirstThunk);
        for(;names->u1.AddressOfData;++names,++addresses) {
            if(IMAGE_SNAP_BY_ORDINAL64(names->u1.Ordinal)) continue;
            const char *name=reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(base+names->u1.AddressOfData)->Name;
            void *replacement=nullptr;
            if(!std::strcmp(name,"ClipCursor")) replacement=reinterpret_cast<void*>(free_clip);
            else if(!std::strcmp(name,"GetKeyState")) replacement=reinterpret_cast<void*>(quiet_key);
            else if(!std::strcmp(name,"GetAsyncKeyState")) replacement=reinterpret_cast<void*>(quiet_async);
            else if(!std::strcmp(name,"GetKeyboardState")) replacement=reinterpret_cast<void*>(quiet_keyboard);
            else if(!std::strcmp(name,"GetActiveWindow")) replacement=reinterpret_cast<void*>(active_window);
            else if(!std::strcmp(name,"XInputGetState")) { replacement=reinterpret_cast<void*>(quiet_xinput); original_xinput=reinterpret_cast<XState>(addresses->u1.Function); }
            if(replacement && patch_count<8) {
                auto slot=reinterpret_cast<void**>(&addresses->u1.Function);
                void *old=*slot;
                if(exchange(slot,replacement)) patches[patch_count++]={slot,old,replacement};
            }
        }
    }
}
LRESULT CALLBACK procedure(HWND hwnd,UINT message,WPARAM wp,LPARAM lp) {
    WNDPROC forward=previous_proc;
    if((options()&2) && ((message==WM_ACTIVATEAPP && !wp) ||
            (message==WM_ACTIVATE && LOWORD(wp)==WA_INACTIVE) || message==WM_KILLFOCUS)) {
        if(options()&1) { ClipCursor(nullptr); ReleaseCapture(); }
        return 0;
    }
    if((options()&2) && !foreground() && (message==WM_INPUT || (message>=WM_KEYFIRST && message<=WM_KEYLAST)))
        return DefWindowProcW(hwnd,message,wp,lp);
    return forward?CallWindowProcW(forward,hwnd,message,wp,lp):DefWindowProcW(hwnd,message,wp,lp);
}
void cleanup() {
    profile_guard::stop();
    if(window && IsWindow(window) && reinterpret_cast<WNDPROC>(GetWindowLongPtrW(window,GWLP_WNDPROC))==procedure)
        SetWindowLongPtrW(window,GWLP_WNDPROC,reinterpret_cast<LONG_PTR>(previous_proc));
    window=nullptr; previous_proc=nullptr;
    for(size_t i=patch_count;i>0;--i) { auto &p=patches[i-1]; if(*p.slot==p.after) exchange(p.slot,p.before); }
    patch_count=0;
    if(link) { link->status=0; link->drawn=0; UnmapViewOfFile(const_cast<Link*>(link)); link=nullptr; }
    if(mapping) { CloseHandle(mapping); mapping=nullptr; }
}
void present(reshade::api::effect_runtime* runtime) {
    DWORD now=GetTickCount();
    if(!link && now-last_open>=500) {
        last_open=now; wchar_t name[64]; std::swprintf(name,64,L"Local\\KotoHud_v2_%lu",GetCurrentProcessId());
        mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
        if(mapping) { link=static_cast<Link*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(Link))); if(!link) { CloseHandle(mapping);mapping=nullptr; } }
    }
    if(!window) {
        HWND candidate=static_cast<HWND>(runtime->get_hwnd()); DWORD pid=0;
        GetWindowThreadProcessId(candidate,&pid);
        if(candidate && pid==GetCurrentProcessId()) {
            SetLastError(0);
            auto old=SetWindowLongPtrW(candidate,GWLP_WNDPROC,reinterpret_cast<LONG_PTR>(procedure));
            if(old) { window=candidate;previous_proc=reinterpret_cast<WNDPROC>(old);hook_imports(); }
        }
    }
    DWORD flags=options();
    profile_guard::update((flags & 4) != 0, now);
    if((flags&1) && !(previous_flags&1)) ClipCursor(nullptr);
    previous_flags=flags;
    LARGE_INTEGER ticks; QueryPerformanceCounter(&ticks); if(!frequency.QuadPart) QueryPerformanceFrequency(&frequency);
    ++frame; if(!sample_time.QuadPart) { sample_time=ticks;sample_frame=frame; }
    double elapsed=double(ticks.QuadPart-sample_time.QuadPart)*1000/frequency.QuadPart;
    if(elapsed>=250) { mean_ms=elapsed/(frame-sample_frame); sample_frame=frame;sample_time=ticks; }
    if(link) {
        link->status=(previous_proc?1:0) | (patch_count?2:0) | profile_guard::status();
        link->reserved2=profile_guard::recovered.load(std::memory_order_relaxed);
        link->presents=frame; link->frame_ms=float(mean_ms);link->fps=mean_ms>0?float(1000/mean_ms):0;link->native_updated=now;
    }
    if(!link || link->version!=2 || !link->updated || now-link->updated>2000) return;
    DWORD sequence=link->sequence; if(sequence&1) return;
    LONG ping=link->ping,delay=link->delay; MemoryBarrier(); if(sequence!=link->sequence) return;
    if(delay<0 && now-measured_at.load()<2000) delay=measured_delay.load();
    ImGui::SetNextWindowPos(ImVec2(12,12),ImGuiCond_Always); ImGui::SetNextWindowBgAlpha(.82f);
    auto style=ImGuiWindowFlags_NoDecoration|ImGuiWindowFlags_NoInputs|ImGuiWindowFlags_NoSavedSettings|ImGuiWindowFlags_AlwaysAutoResize|ImGuiWindowFlags_NoFocusOnAppearing|ImGuiWindowFlags_NoNav;
    if(ImGui::Begin("##ScoKotoHud",nullptr,style)) {
        if(ping>0) ImGui::Text("Ping %ld ms",ping); else ImGui::TextUnformatted("Ping --");
        ImGui::SameLine();
        if(mean_ms>0) ImGui::Text("  %.0f FPS   %.2f ms/image",1000/mean_ms,mean_ms); else ImGui::TextUnformatted("FPS --   -- ms/image");
        ImGui::SameLine(); if(delay>=0) ImGui::Text("  Retard %ld frames",delay);else ImGui::TextUnformatted("  Retard -- frames");
        link->drawn=now;
    }
    ImGui::End();
}
}
// Future engine instrumentation calls this with actual simulation frame IDs.
// This addon does not discover those IDs or derive them from RTT/render timing.
extern "C" __declspec(dllexport) void KotoHudReportInputFrames(unsigned long long captured,unsigned long long applied) {
    if(applied<captured || applied-captured>120) { measured_delay=-1;return; }
    measured_delay=static_cast<LONG>(applied-captured);measured_at=GetTickCount();
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if(reason==DLL_PROCESS_ATTACH) {
        // Loader threads can have less than 64 KiB of stack remaining.
        static wchar_t path[32768];
        const DWORD length = GetModuleFileNameW(nullptr, path, ARRAYSIZE(path));
        if (!length || length >= ARRAYSIZE(path)) return FALSE;
        auto name=std::wcsrchr(path,L'\\');
        if(_wcsicmp(name?name+1:path,L"NSUNSC.exe")) return FALSE;
        if(!reshade::register_addon(module)) return FALSE;
        reshade::register_event<reshade::addon_event::reshade_overlay>(present);
    } else if(reason==DLL_PROCESS_DETACH) { cleanup();reshade::unregister_addon(module); }
    return TRUE;
}
