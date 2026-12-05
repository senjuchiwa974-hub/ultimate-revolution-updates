import csv
import ctypes
from ctypes import wintypes
from collections import deque
import math
import os
from pathlib import Path
import subprocess
import threading
import time
import tkinter as tk
from koto_ping import AsyncMatchPing
from koto_display import GameWindow
from koto_focus import GameFocus
from koto_hud_link import HudLink, FREE_MOUSE, BACKGROUND, PROFILE_GUARD, PROFILE_ARMED, PROFILE_REFUSED
from koto_metrics import FrameWindow, SessionLog
from sco_updates import digest


def addon_provenance(game, bundled=None):
    """Read-only identity check; a matching file does not prove it was loaded."""
    target=Path(game).parent/'KotoHud.addon64'
    bundled=Path(bundled) if bundled is not None else Path(__file__).parent/'assets/hud/KotoHud.addon64'
    try:
        if target.is_symlink():return {'addon_state':'symlink'}
        if not target.is_file():return {'addon_state':'absent'}
        actual=digest(target)
        expected=digest(bundled) if bundled.is_file() else None
        return {'addon_state':'bundled_match' if actual==expected else 'unverified',
                'addon_sha256':actual,'bundled_sha256':expected}
    except OSError:
        return {'addon_state':'unreadable'}


def presentation_fields(row):
    # PresentMon v1 fields are optional; keep unavailable values as None.
    def number(field):
        try:
            value = float(row[field])
            return value if math.isfinite(value) and value >= 0 else None
        except (ValueError, KeyError, TypeError):
            return None
    drop = row.get('Dropped')
    dropped = drop in ('1','true','True') if drop in ('0','1','false','true','False','True') else None
    return dict(display_gap_ms=number('MsBetweenDisplayChange'),
                gpu_active_ms=number('MsGPUActive'),
                render_complete_ms=number('MsUntilRenderComplete'),
                dropped=dropped, present_mode=row.get('PresentMode') or None)


def hud_text(pid, stats, ping, now, input_delay=None):
    latency = f'Ping {ping} ms' if ping is not None else 'Ping —'
    delay = f'Retard {input_delay} frames' if isinstance(input_delay, int) and 0 <= input_delay <= 120 else 'Retard — frames'
    if stats and not isinstance(stats, dict):
        stats = dict(observed_at=stats[0], pid=stats[1], fps=stats[2], frame_ms=1000/stats[2] if stats[2]>0 else 0)
    if not stats or stats['pid'] != pid or now-stats['observed_at'] >= 2 or stats['fps'] <= 0:
        return f'{latency}   FPS —   — ms/image   {delay}'
    return f"{latency}   {stats['fps']:.0f} FPS   {stats['frame_ms']:.2f} ms/image   {delay}"


class Monitor:
    def __init__(self, app):
        self.app = app
        self.ping = AsyncMatchPing()
        self.session = None
        self.last_focus = None
        self.last_native = None
        self.last_profile = None
        self.link = HudLink()
        self.game_window = None
        self.capture = self.hud = None
        self.stats = None
        self.started = False
        self.passive = False
        self.timer = None
        self.focus = GameFocus()
        self.placement = None
        self.displayed_fps = None

    def start(self, game, *, passive=False):
        self.close()
        self.passive = passive
        self.game_window = GameWindow(game)
        self.link.flags = (FREE_MOUSE if self.app.free_mouse.get() else 0) | (BACKGROUND if self.app.background.get() else 0) | (PROFILE_GUARD if self.app.profile_guard.get() else 0)
        self.focus.enabled = self.app.free_mouse.get()
        if self.session:
            self.session.close()
        try:
            self.session = SessionLog(self.app.root_dir / 'user' / 'diagnostics', mode='base' if passive else 'koto', compact=True)
            self.session.write('environment', **addon_provenance(game))
        except OSError:
            self.session = None  # Diagnostic storage must not stop gameplay or heartbeat.
        self.last_focus = None
        if self.capture and self.capture.poll() is None:
            return
        path = Path(__file__).parent / 'assets/presentmon/PresentMon.exe'
        command = [str(path), '--process_name', 'NSUNSC.exe', '--session_name',
                   f'KotoFPS{os.getpid()}', '--output_stdout', '--v1_metrics',
                   '--no_console_stats', '--no_track_input',
                   '--terminate_on_proc_exit']
        self.stats = None
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       text=True, errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as error:
            self.capture = None
            if self.session:
                self.session.write('capture_unavailable', reason=str(error))
        else:
            self.capture = process
            threading.Thread(target=self.read_frames, args=(process,), daemon=True).start()
        if not self.started:
            self.started = True
            self.refresh()

    def read_frames(self, process):
        metrics = FrameWindow(detail_interval=.25)
        session = self.session
        with process.stdout:
            for row in csv.DictReader(process.stdout):
                if self.capture is not process:
                    return
                try:
                    timestamp = float(row['TimeInSeconds'])
                    pid = int(row['ProcessID'])
                    chain = row['SwapChainAddress']
                except (ValueError, KeyError, TypeError):
                    continue
                stats = metrics.add(pid, chain, timestamp)
                if stats is not None:
                    self.stats = stats
                    if session:
                        session.write('frame', pid=pid, chain=chain, presentation_s=timestamp,
                                           gap_ms=stats['latest_gap_ms'], fps=stats['fps'],
                                           p95_ms=stats['p95_frame_ms'], **presentation_fields(row))

    def refresh(self):
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = wintypes.HWND
        hwnd = u.GetForegroundWindow()
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if self.game_window:
            self.game_window.update(hwnd, pid.value)
        stats = self.stats
        if self.passive:
            visible = bool(self.game_window and self.game_window.handle and pid.value == self.game_window.pid)
            game_pid = self.game_window.pid if self.game_window and self.game_window.handle else None
            ping, stamp = self.ping.poll(game_pid)
            if self.session:
                self.session.rtt(stamp, ping, foreground=visible)
                if self.last_focus != visible:
                    self.last_focus = visible
                    self.session.write('focus', foreground=visible)
            if self.started:
                self.timer = self.app.after(250,self.refresh)
            return
        self.focus.update(hwnd, pid.value, self.game_window.pid if self.game_window else None)
        visible = self.game_window and self.game_window.handle and pid.value == self.game_window.pid
        self.link.flags = (FREE_MOUSE if self.app.free_mouse.get() else 0) | (BACKGROUND if self.app.background.get() else 0) | (PROFILE_GUARD if self.app.profile_guard.get() else 0)
        self.focus.enabled = self.app.free_mouse.get()
        game_pid = self.game_window.pid if self.game_window and self.game_window.handle else None
        ping, measured_at = self.ping.poll(game_pid)
        native = self.link.update(game_pid, ping) if game_pid else False
        if game_pid and native != self.last_native:
            self.last_native = native
            self.app.status.set('HUD natif actif · retard moteur non mesuré' if native else 'HUD externe · addon natif non confirmé, arrière-plan non garanti')
        profile_state=(self.link.native_status & (PROFILE_ARMED | PROFILE_REFUSED), self.link.profile_recoveries) if native else (0, self.link.profile_recoveries)
        if game_pid and profile_state != self.last_profile:
            self.last_profile=profile_state
            flags, count=profile_state
            if flags & PROFILE_ARMED:
                self.app.status.set(f'Protection profils Steam active - {count} recuperation(s)')
            elif flags & PROFILE_REFUSED:
                self.app.status.set('Protection profils refusee : version ou addon incompatible.')
            elif self.app.profile_guard.get():
                self.app.status.set('Protection profils Steam inactive ou non confirmee.')
            if self.session:
                self.session.write('profile_guard', armed=bool(flags & PROFILE_ARMED), refused=bool(flags & PROFILE_REFUSED), recovered=count)
        if self.session:
            self.session.rtt(measured_at, ping, foreground=bool(visible))
            if self.last_focus != bool(visible):
                self.last_focus = bool(visible)
                self.session.write('focus', foreground=bool(visible), native_status=self.link.native_status)
        if visible and not native:
            if self.hud is None:
                self.hud = tk.Toplevel(self.app)
                self.hud.withdraw()
                self.hud.overrideredirect(True)
                self.label = tk.Label(self.hud, bg='#171719', fg='white', font=('Reggae One',10), padx=8, pady=4)
                self.label.pack()
                self.hud.update_idletasks()
                u.GetParent.argtypes = [wintypes.HWND]
                u.GetParent.restype = wintypes.HWND
                handle = wintypes.HWND(u.GetParent(self.hud.winfo_id()) or self.hud.winfo_id())
                style = u.GetWindowLongW(handle,-20)
                u.SetWindowLongW(handle,-20,style | 0x08000000 | 0x20 | 0x80 | 0x80000)
                u.SetLayeredWindowAttributes(handle, 0, 235, 2)
                self.hud.deiconify()
            frames = stats if self.capture and self.capture.poll() is None else None
            fps = hud_text(pid.value, frames, ping, time.monotonic())
            if fps != self.displayed_fps:
                self.label.configure(text=fps)
                self.hud.update_idletasks()
                self.displayed_fps = fps
            origin = wintypes.POINT(12,12)
            u.ClientToScreen(wintypes.HWND(hwnd),ctypes.byref(origin))
            handle = wintypes.HWND(u.GetParent(self.hud.winfo_id()) or self.hud.winfo_id())
            placement = (origin.x,origin.y,self.label.winfo_reqwidth(),self.label.winfo_reqheight())
            if placement != self.placement and u.SetWindowPos(handle,-1,*placement,0x10 | 0x40):
                self.placement = placement
        elif self.hud and self.placement is not None:
            handle = wintypes.HWND(u.GetParent(self.hud.winfo_id()) or self.hud.winfo_id())
            u.ShowWindow(handle,0)
            self.placement = None
        if self.started:
            self.timer = self.app.after(250,self.refresh)

    def close(self):
        if self.session:
            try:
                self.session.close()
            except OSError as error:
                self.app.status.set('Journal non finalisé : ' + str(error))
            self.session = None
        if self.game_window:
            self.game_window.close()
            self.game_window = None
        self.ping.close()
        self.link.close()
        self.started = False
        if self.timer is not None:
            self.app.after_cancel(self.timer)
            self.timer = None
        if self.hud is not None:
            self.hud.destroy()
            self.hud = None
        self.last_native = self.last_profile = None
        self.placement = self.displayed_fps = self.stats = None
        self.focus = GameFocus()
        process = self.capture
        self.capture = None
        if process and process.poll() is None:
            # Ask PresentMon to release its ETW session before exiting.
            try:
                subprocess.run([process.args[0], '--session_name', f'KotoFPS{os.getpid()}',
                            '--terminate_existing_session'], timeout=5,
                               creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
            except (OSError, subprocess.TimeoutExpired):
                process.terminate()
