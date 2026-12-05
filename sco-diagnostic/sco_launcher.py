"""SCO KOTO EDITION desktop launcher. Rollback is not yet enabled."""
from pathlib import Path
import ctypes
import json
import os
import queue
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox
import urllib.error
from sco_config import PRODUCT, VERSION, SEQUENCE, FEED_URL, public_key
from sco_updates import fetch, verify_manifest, install, previous, state, atomic_json, MAX_MANIFEST
from diagnostic_runner import DEFAULT_EXE
from diagnostics import STEAM_URI
from sco_probe_manager import prepare_steam_launch
from koto_monitor import Monitor
from koto_video import video_profile
from koto_hud_install import prepare_hud
from koto_sync import sync_text
from network_report import export_report

BG='#f4f0e8'; INK='#262328'; RED='#9c292d'; MUTED='#746d6a'; PAPER='#fffcf6'

class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(PRODUCT);self.geometry('820x680');self.minsize(720,620);self.configure(bg=BG)
        font=Path(__file__).parent/'assets/fonts/ReggaeOne-Regular.ttf'
        if os.name=='nt': ctypes.windll.gdi32.AddFontResourceExW(str(font),0x10,0)
        self.display_font='Reggae One'
        self.option_add('*Font',('Reggae One',10))
        self.root_dir=Path(os.environ.get('SCO_KOTO_ROOT',str(Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent)))
        self.settings_path=self.root_dir/'user/settings.json'
        self.events=queue.Queue();self.busy=False;self.pending=None
        self.monitor = Monitor(self)
        self.free_mouse = tk.BooleanVar(value=True)
        self.background = tk.BooleanVar(value=True)
        self.features_path = self.root_dir / 'user' / 'hud-options.json'
        try:
            options = json.loads(self.features_path.read_text())
            self.free_mouse.set(options.get('free_mouse', True) is not False)
            self.background.set(options.get('background', True) is not False)
        except (OSError, ValueError, AttributeError):
            pass
        self.sync_path = self.root_dir / 'user' / 'display-sync.json'
        self.sync = tk.BooleanVar(value=True)
        try:
            self.sync.set(json.loads(self.sync_path.read_text()) is not False)
        except (OSError, ValueError):
            pass
        self.path=tk.StringVar(value=str(DEFAULT_EXE));self.status=tk.StringVar(value='')
        try:self.path.set(json.loads(self.settings_path.read_text())['game'])
        except (OSError,ValueError,KeyError):pass
        self.explicit_path=False
        game_path=self.root_dir/'user/game-path.txt'
        if game_path.is_file():
            self.path.set(game_path.read_text(encoding='utf-8-sig').strip())
            self.explicit_path=True
        self.protocol('WM_DELETE_WINDOW',self.close)
        header=tk.Frame(self,bg=INK)
        header.pack(fill='x')
        self.label(header,PRODUCT,22,'#fff8e9',INK,self.display_font).pack(side='left',padx=28,pady=20)
        self.label(header,'v'+VERSION,11,'#ddd3c4',INK).pack(side='right',padx=28)
        self.body=tk.Frame(self,bg=BG)
        self.body.pack(fill='both',expand=True,padx=28,pady=(20,0))
        self.label(self,'',10,MUTED,textvariable=self.status,wraplength=535).pack(anchor='w',padx=28,pady=8)
        self.home()
        self.after(100,self.poll)

    def label(self,parent,text,size=10,color=INK,bg=None,family='Reggae One',**kw):
        return tk.Label(parent,text=text,bg=bg or BG,fg=color,font=(family,size),justify='left',anchor='w',**kw)
    def button(self,parent,text,command,primary=False):
        return tk.Button(parent,text=text,command=command,bg=RED if primary else '#e6ded2',fg='white' if primary else INK,activebackground='#7c2024' if primary else '#d8cdbe',activeforeground='white' if primary else INK,relief='flat',padx=19,pady=12,cursor='hand2',font=('Reggae One',10,'bold'))
    def reset(self):
        for child in self.body.winfo_children():child.destroy()
    def home(self):
        self.reset()
        for title, action, primary in (
            ('Jeu de base', self.launch_base, False),
            ('Koto Edition', self.launch, True),
            ('Diagnostic online', self.online_diagnostics, False),
            ('Patch note', self.updates, False),
        ):
            button=self.button(self.body,title,action,primary)
            button.configure(anchor='w',font=(self.display_font,15),pady=12)
            button.pack(fill='x',pady=(0,8))

    def online_diagnostics(self):
        self.reset()
        self.label(self.body,'Diagnostic online',18).pack(anchor='w',pady=(0,8))
        self.label(self.body,'Lance Koto Edition, joue un combat puis ferme le jeu. Le rapport sépare les ralentissements au premier plan des passages en arrière-plan.',10,wraplength=620).pack(anchor='w',pady=4)
        live = self.label(self.body,'',11,RED,wraplength=620)
        live.pack(anchor='w',pady=8)
        self.label(self.body,'Sync expérimentale : lecture seule. Les valeurs internes doivent encore être vérifiées en combat. Le délai des commandes et les retransmissions restent non mesurés.',10,wraplength=620).pack(anchor='w',pady=4)
        self.button(self.body,'Lancer Koto Edition avec diagnostic',self.launch,True).pack(anchor='w',pady=4)
        self.button(self.body,'Analyser la dernière session terminée',self.analyze_last_session).pack(anchor='w',pady=4)
        self.button(self.body,'Ouvrir les journaux',self.open_diagnostics).pack(anchor='w',pady=4)
        self.button(self.body,'Retour',self.home).pack(anchor='w',pady=4)
        def refresh_live():
            if not live.winfo_exists():
                return
            observer = self.monitor.sync_observer
            live.configure(text=sync_text(observer.value))
            self.after(500,refresh_live)
        refresh_live()

    def analyze_last_session(self):
        directory = self.root_dir / 'user' / 'diagnostics'
        active = self.monitor.session.path if self.monitor.session else None
        files = [p for p in directory.glob('SCO-session-*.jsonl')
                 if p != active and p.with_suffix('.summary.json').is_file()]
        if not files:
            messagebox.showinfo(PRODUCT,'Aucune session terminée. Ferme le jeu ou le launcher après le combat, puis rouvre le launcher pour analyser le journal.')
            return
        try:
            path = max(files,key=lambda p:p.stat().st_mtime_ns)
            result = export_report(path)
            os.startfile(str(result))
            self.status.set('Rapport créé : '+result.name)
        except (OSError,ValueError) as error:
            messagebox.showerror(PRODUCT,str(error))

    def updates(self):
        self.reset()
        bar=tk.Frame(self.body,bg=BG)
        bar.pack(fill='x')
        self.label(bar,'Patch note',18,INK,family=self.display_font).pack(side='left')
        self.button(bar,'Retour',self.home).pack(side='right')
        self.label(self.body,'Version '+VERSION,13,RED).pack(anchor='w',pady=(12,3))
        self.label(self.body,'HUD : FPS, ping, ms/image, retard des commandes (— tant que non mesuré). ReShade 6.8.0 avec extensions requis pour le module natif.',11,wraplength=500).pack(anchor='w',pady=(0,4))
        tk.Checkbutton(self.body, text='Synchronisation verticale', variable=self.sync,
                       bg=BG, command=self.save_sync).pack(anchor='w', pady=(0,6))
        tk.Checkbutton(self.body, text='Souris libre entre les écrans', variable=self.free_mouse, bg=BG, command=self.save_features).pack(anchor='w')
        tk.Checkbutton(self.body, text='Continuer en arrière-plan (addon natif, expérimental)', variable=self.background, bg=BG, command=self.save_features).pack(anchor='w')
        self.button(self.body,'Ouvrir les journaux de diagnostic',self.open_diagnostics).pack(anchor='w',pady=4)
        actions=tk.Frame(self.body,bg=BG)
        actions.pack(anchor='w')
        self.button(actions,'Vérifier les mises à jour',self.check_update,True).pack(side='left')
        if self.pending:
            self.button(actions,'Installer '+self.pending[1]['version'],self.apply_update).pack(side='left',padx=6)
            self.label(self.body,self.pending[1].get('notes',''),10,MUTED,wraplength=500).pack(anchor='w')
        self.button(self.body,'Version précédente',self.restore_previous).pack(anchor='w',pady=6)

    def save_features(self):
        try:
            atomic_json(self.features_path, {'free_mouse':self.free_mouse.get(),'background':self.background.get()})
        except OSError as error:
            messagebox.showerror(PRODUCT,str(error))

    def open_diagnostics(self):
        directory = self.root_dir / 'user' / 'diagnostics'
        directory.mkdir(parents=True, exist_ok=True)
        os.startfile(str(directory))

    def save_sync(self):
        try:
            atomic_json(self.sync_path, self.sync.get())
        except OSError as error:
            self.sync.set(not self.sync.get())
            messagebox.showerror(PRODUCT,str(error))

    def launch_base(self):
        if self.busy:return
        try:
            self.monitor.close()
            game=prepare_steam_launch(self.path.get(),explicit=self.explicit_path)
            video_profile(game,self.root_dir/"user",False)
            os.startfile(STEAM_URI)
            self.status.set('Jeu de base demandé à Steam.')
        except (OSError,ValueError,RuntimeError) as error:
            messagebox.showerror(PRODUCT,str(error))

    def launch(self):
        if self.busy:return
        try:
            game=prepare_steam_launch(self.path.get(),explicit=self.explicit_path)
            video_profile(game,self.root_dir/"user",True,self.sync.get())
            native = prepare_hud(game)
            try:
                os.startfile(STEAM_URI)
            except OSError:
                video_profile(game,self.root_dir/"user",False)
                raise
            self.monitor.start(game)
            self.status.set('Koto Edition · HUD en jeu' if native else 'Koto Edition · HUD externe')
        except (OSError,ValueError,RuntimeError) as error:
            messagebox.showerror(PRODUCT,str(error))

    def work(self,kind,fn):
        if self.busy:return
        self.busy=True;self.status.set('Opération en cours…')
        def run():
            try:self.events.put((kind,fn(),None))
            except Exception as e:self.events.put((kind,None,e))
        threading.Thread(target=run,daemon=True).start()
    def check_update(self):
        def run():
            raw=fetch(FEED_URL,MAX_MANIFEST);m=verify_manifest(raw,public_key())
            return (raw,m) if m['sequence']>max(SEQUENCE,state(self.root_dir)['highest_sequence']) else None
        self.work('check',run)
    def apply_update(self):
        if not self.pending:return
        raw,m=self.pending
        def run():
            with tempfile.TemporaryDirectory(prefix='sco-download-',dir=self.root_dir) as tmp:
                archive=Path(tmp)/'release.zip';fetch(m['url'],m['size'],archive)
                return install(self.root_dir,archive,raw,public_key())
        self.work('installed',run)
    def restore_previous(self):self.work('installed',lambda:previous(self.root_dir,public_key()))
    def poll(self):
        try:
            while True:
                kind,result,error=self.events.get_nowait();self.busy=False
                if error:
                    message='Aucune version SCO publiée sur ce canal pour le moment.' if isinstance(error,urllib.error.HTTPError) and error.code==404 else str(error)
                    self.status.set(message);continue
                if kind=='check':
                    self.pending=result;self.updates();self.status.set('Nouvelle version vérifiée, prête à installer.' if result else 'Tu disposes de la dernière version de ce canal.')
                elif kind=='installed':
                    self.pending=None;self.status.set('Version '+result['version']+' prête. Ferme et rouvre le launcher pour l’utiliser.')
        except queue.Empty:pass
        self.after(100,self.poll)
    def close(self):
        if self.busy:self.status.set('Attends la fin de l’opération avant de fermer le launcher.');return
        try:self.monitor.close()
        finally:self.destroy()

def self_test(destination):
    # Application-owned widget test, without sending desktop input.
    import tkinter.font as tkfont
    app=Launcher()
    result={'font_loaded':'Reggae One' in tkfont.families(app),'pages':[],'errors':[]}
    try:
        for geometry in ['820x680','720x620']:
            app.geometry(geometry)
            for name in ['home','updates']:
                getattr(app,name)();app.update_idletasks()
                def inspect(widget):
                    for child in widget.winfo_children():
                        if child.winfo_ismapped():
                            if child.winfo_x()<0 or child.winfo_y()<0 or child.winfo_x()+child.winfo_width()>widget.winfo_width()+2 or child.winfo_y()+child.winfo_height()>widget.winfo_height()+2:
                                result['errors'].append(geometry+'/'+name+'/'+str(child))
                            inspect(child)
                inspect(app)
                result['pages'].append({'page':name,'geometry':geometry})
        atomic_json(destination,result)
    finally:app.destroy()
    return 0 if result['font_loaded'] and not result['errors'] else 1

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--self-test':raise SystemExit(self_test(sys.argv[2]))
    if sys.argv[1:] == ['--verify-update-feed']:
        verify_manifest(fetch(FEED_URL, MAX_MANIFEST), public_key())
        raise SystemExit(0)
    app = Launcher()
    if sys.argv[1:] == ['--koto']:
        app.after(100, app.launch)
    app.mainloop()
