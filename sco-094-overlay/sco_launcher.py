"""SCO KOTO EDITION desktop launcher. Rollback is not yet enabled."""
from pathlib import Path
import ctypes
import json
import os
import queue
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import messagebox
import urllib.error
from sco_config import PRODUCT, VERSION, SEQUENCE, FEED_URL, public_key
from sco_updates import fetch, verify_manifest, install, previous, state, atomic_json, MAX_MANIFEST
from diagnostic_runner import DEFAULT_EXE
from diagnostics import STEAM_URI
from sco_probe_manager import prepare_steam_launch, game_running
from koto_monitor import Monitor
from koto_video import video_profile
from koto_hud_install import prepare_hud
from sco_launch_guard import guard_game, disable_koto_hud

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
        self.session_game = None
        self.session_seen = False
        self.session_deadline = 0
        self.free_mouse = tk.BooleanVar(value=True)
        self.background = tk.BooleanVar(value=True)
        self.profile_guard = tk.BooleanVar(value=True)
        self.features_path = self.root_dir / 'user' / 'hud-options.json'
        try:
            options = json.loads(self.features_path.read_text())
            self.free_mouse.set(options.get('free_mouse', True) is not False)
            self.background.set(options.get('background', True) is not False)
            self.profile_guard.set(options.get('profile_guard', True) is not False)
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
        self.after(1500,self.watch_session)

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
            ('Patch note', self.updates, False),
        ):
            button=self.button(self.body,title,action,primary)
            button.configure(anchor='w',font=(self.display_font,15),pady=12)
            button.pack(fill='x',pady=(0,8))

    def updates(self):
        self.reset()
        bar=tk.Frame(self.body,bg=BG)
        bar.pack(fill='x')
        self.label(bar,'Patch note',18,INK,family=self.display_font).pack(side='left')
        self.button(bar,'Retour',self.home).pack(side='right')
        self.label(self.body,'Version '+VERSION,13,RED).pack(anchor='w',pady=(12,3))
        self.label(self.body,'Stabilite : diagnostic de cadence optimise, ping asynchrone, reprise du profil video apres incident.',10,MUTED,wraplength=520).pack(anchor='w')
        self.label(self.body,'Profils Steam : protection experimentale en session KOTO. Aucun patch disque NSUNSC.exe.',10,MUTED,wraplength=500).pack(anchor='w',pady=(0,3))
        self.label(self.body,'HUD : FPS, ping, ms/image, retard des commandes (— tant que non mesuré). ReShade 6.8.0 avec extensions requis pour le module natif.',11,wraplength=500).pack(anchor='w',pady=(0,4))
        tk.Checkbutton(self.body, text='Synchronisation verticale', variable=self.sync,
                       bg=BG, command=self.save_sync).pack(anchor='w', pady=(0,6))
        tk.Checkbutton(self.body, text='Souris libre entre les écrans', variable=self.free_mouse, bg=BG, command=self.save_features).pack(anchor='w')
        tk.Checkbutton(self.body, text='Continuer en arrière-plan (addon natif, expérimental)', variable=self.background, bg=BG, command=self.save_features).pack(anchor='w')
        tk.Checkbutton(self.body,text='Protection experimentale des profils Steam',variable=self.profile_guard,bg=BG,command=self.save_features).pack(anchor='w')
        self.button(self.body,'Ouvrir les journaux de diagnostic',self.open_diagnostics).pack(anchor='w',pady=4)
        diagnostics=tk.Frame(self.body,bg=BG)
        diagnostics.pack(anchor='w',pady=2)
        for label, action in (('Restaurer sans lancer',self.recover_base),
                              ('Mesurer le jeu de base',lambda:self.launch_base(measure=True))):
            button=self.button(diagnostics,label,action)
            button.configure(pady=5)
            button.pack(side='left',padx=(0,6))
        actions=tk.Frame(self.body,bg=BG)
        actions.pack(anchor='w')
        self.button(actions,'Vérifier les mises à jour',self.check_update,True).pack(side='left')
        if self.pending:
            self.button(actions,'Installer '+self.pending[1]['version'],self.apply_update).pack(side='left',padx=6)
            self.label(self.body,self.pending[1].get('notes',''),10,MUTED,wraplength=500).pack(anchor='w')
        self.button(self.body,'Version précédente',self.restore_previous).pack(anchor='w',pady=6)

    def save_features(self):
        try:
            atomic_json(self.features_path, {'free_mouse':self.free_mouse.get(),'background':self.background.get(),'profile_guard':self.profile_guard.get()})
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

    def recover_base(self):
        # Recovery is explicit and never touches a running game.
        if self.busy:return
        try:
            if self.session_game is not None and not self.session_seen and time.monotonic()<self.session_deadline:
                raise RuntimeError('Attends la fin du demarrage de la session Koto.')
            if game_running():
                raise RuntimeError('Ferme Connections avant la restauration.')
            game=prepare_steam_launch(self.path.get(),explicit=self.explicit_path)
            guard_game(game,running=game_running)
            self.monitor.close()
            video_profile(game,self.root_dir/'user',False)
            disable_koto_hud(game,running=game_running)
            self.session_game=None
            self.status.set('Jeu de base restaure ; aucun lancement Steam demande.')
        except (OSError,ValueError,RuntimeError) as error:
            messagebox.showerror(PRODUCT,str(error))

    def launch_base(self, *, measure=False):
        if self.busy:return
        try:
            if self.session_game is not None and not self.session_seen and time.monotonic()<self.session_deadline:
                raise RuntimeError('Attends la fin du demarrage de la session Koto.')
            if game_running():
                raise RuntimeError('Ferme Connections avant de choisir ce mode.')
            game=prepare_steam_launch(self.path.get(),explicit=self.explicit_path)
            guard_game(game, running=game_running)
            self.monitor.close()
            video_profile(game,self.root_dir/"user",False)
            disable_koto_hud(game,running=game_running)
            self.session_game=None
            os.startfile(STEAM_URI)
            self.status.set('Jeu de base demande a Steam, addon Koto desactive.')
            if measure:
                self.session_game=game
                self.session_seen=False
                self.session_deadline=time.monotonic()+120
                self.monitor.start(game,passive=True)
                self.status.set('Diagnostic du jeu de base : aucun HUD Koto ni protection active.')
        except (OSError,ValueError,RuntimeError) as error:
            messagebox.showerror(PRODUCT,str(error))

    def launch(self):
        if self.busy:return
        try:
            if self.session_game is not None:
                if not self.session_seen and time.monotonic()<self.session_deadline:
                    raise RuntimeError('Une session Koto est deja en cours de demarrage.')
                self.finish_session()
            if game_running():
                raise RuntimeError('Ferme Connections avant de choisir ce mode.')
            game=prepare_steam_launch(self.path.get(),explicit=self.explicit_path)
            guard_game(game,koto=True,running=game_running)
            video_profile(game,self.root_dir/"user",True,self.sync.get())
            try:
                native=prepare_hud(game)
                os.startfile(STEAM_URI)
            except (OSError,ValueError,RuntimeError):
                video_profile(game,self.root_dir/"user",False)
                disable_koto_hud(game,running=game_running)
                raise
            self.session_game=game
            self.session_seen=False
            self.session_deadline=time.monotonic()+120
            self.monitor.start(game)
            self.status.set('Koto Edition - attente de confirmation du module natif' if native else 'Koto Edition - HUD externe, protection profils inactive')
        except (OSError,ValueError,RuntimeError) as error:
            messagebox.showerror(PRODUCT,str(error))

    def finish_session(self):
        game=self.session_game
        if game is None:return
        if game_running():
            raise RuntimeError('Ferme Connections avant de terminer la session Koto.')
        self.monitor.close()
        video_profile(game,self.root_dir/'user',False)
        disable_koto_hud(game,running=game_running)
        self.session_game=None
        self.status.set('Session Koto terminee. Profil video restaure ; addon Koto retire.')

    def watch_session(self):
        try:
            if self.session_game is not None:
                if game_running():
                    self.session_seen=True
                elif self.session_seen or time.monotonic()>=self.session_deadline:
                    self.finish_session()
        except (OSError,ValueError,RuntimeError) as error:
            self.status.set('Restauration Koto en attente : '+str(error))
        finally:
            self.after(1500,self.watch_session)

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
        if self.busy:self.status.set("Attends la fin de l'operation avant de fermer le launcher.");return
        try:
            if self.session_game is not None:
                if game_running() or not self.session_seen and time.monotonic()<self.session_deadline:
                    self.status.set('Ferme Connections ou attends la fin du demarrage pour restaurer le mode de base.');return
                self.finish_session()
            else:
                self.monitor.close()
        except (OSError,ValueError,RuntimeError) as error:
            messagebox.showerror(PRODUCT,str(error));return
        self.destroy()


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
