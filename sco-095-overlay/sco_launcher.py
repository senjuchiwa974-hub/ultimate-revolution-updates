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

from koto_theme import HeroArtwork, find_artwork

BG='#151017'; INK='#fff0e7'; RED='#a92f3f'; MUTED='#c4afb6'; PAPER='#231923'
GOLD='#f2bd76'; BORDER='#49323d'

class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(PRODUCT);self.geometry('980x660');self.minsize(780,620);self.configure(bg=BG)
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
        self.mode=tk.StringVar(value='koto')
        self.logo=tk.PhotoImage(file=str(Path(__file__).parent/'assets/koto-wordmark.png'),master=self)
        self.emblem=tk.PhotoImage(file=str(Path(__file__).parent/'assets/koto-emblem.png'),master=self)
        self.small_logo=self.emblem.subsample(2,2)
        self.art=find_artwork()
        self.page='home'
        header=tk.Frame(self,bg=PAPER)
        header.pack(fill='x')
        tk.Label(header,image=self.small_logo,bg=PAPER).pack(side='left',padx=(18,10),pady=4)
        brand=tk.Frame(header,bg=PAPER);brand.pack(side='left')
        self.label(brand,'SCO KOTO EDITION',17,INK,PAPER,self.display_font).pack(anchor='w')
        self.label(brand,'KEEP OVERCOMING THE OBSTACLES',8,GOLD,PAPER).pack(anchor='w')
        self.label(header,'V'+VERSION,11,GOLD,PAPER).pack(side='right',padx=18)
        nav=tk.Frame(self,bg=BG);nav.pack(fill='x',padx=22,pady=(12,4))
        for name,action in [('Accueil',self.home),('Mises à jour',self.updates),('Options',self.options),('Diagnostics',self.diagnostics_page)]:
            self.button(nav,name,action,compact=True).pack(side='left',padx=(0,8))
        self.body=tk.Frame(self,bg=BG)
        self.body.pack(fill='both',expand=True,padx=22,pady=(8,12))
        footer=tk.Frame(self,bg=PAPER);footer.pack(fill='x',side='bottom')
        self.label(footer,'',9,MUTED,PAPER,textvariable=self.status,wraplength=490).pack(side='left',fill='x',expand=True,padx=16,pady=9)
        self.button(footer,'Quitter',self.close,compact=True).pack(side='right',padx=14,pady=7)
        self.status.set('Prêt • Une installation Steam, deux modes de jeu')
        self.home()
        self.after(100,self.poll)
        self.after(1500,self.watch_session)

    def label(self,parent,text,size=10,color=INK,bg=None,family='Segoe UI',**kw):
        return tk.Label(parent,text=text,bg=bg or BG,fg=color,font=(family,size),justify='left',anchor='w',**kw)

    def button(self,parent,text,command,primary=False,compact=False):
        return tk.Button(parent,text=text,command=command,bg=RED if primary else PAPER,fg=INK,activebackground='#c74050' if primary else BORDER,activeforeground='white',relief='flat',padx=13 if compact else 19,pady=6 if compact else 11,cursor='hand2',font=('Segoe UI',10,'bold'),highlightthickness=0)

    def reset(self):
        for child in self.body.winfo_children():child.destroy()

    def heading(self,title,subtitle):
        self.label(self.body,title,22,GOLD,family=self.display_font).pack(anchor='w',pady=(0,5))
        self.label(self.body,subtitle,11,MUTED,wraplength=690).pack(anchor='w',pady=(0,16))

    def home(self):
        self.reset();self.page='home'
        self.body.grid_columnconfigure(0,weight=5,uniform='main')
        self.body.grid_columnconfigure(1,weight=4,uniform='main')
        self.body.grid_rowconfigure(0,weight=1)
        hero=HeroArtwork(self.body,self.art,self.logo)
        hero.grid(row=0,column=0,sticky='nsew',padx=(0,12))
        panel=tk.Frame(self.body,bg=PAPER,highlightbackground=BORDER,highlightthickness=1)
        panel.grid(row=0,column=1,sticky='nsew')
        self.label(panel,'MODE DE JEU',16,GOLD,PAPER,self.display_font).pack(anchor='w',padx=18,pady=(17,2))
        self.label(panel,'Choisis ton expérience',10,MUTED,PAPER).pack(anchor='w',padx=18,pady=(0,12))
        for value,title,detail in [('base','BASE','Jeu original via Steam'),('koto','KOTO EDITION','HUD, ping et options KOTO')]:
            card=tk.Frame(panel,bg=BG);card.pack(fill='x',padx=18,pady=(0,7))
            tk.Radiobutton(card,text=title,variable=self.mode,value=value,indicatoron=False,command=self.refresh_mode,bg=BG,fg=INK,selectcolor=RED,activebackground=BORDER,activeforeground=INK,relief='flat',anchor='w',padx=12,pady=7,font=('Segoe UI',12,'bold'),cursor='hand2').pack(fill='x')
            self.label(card,detail,9,MUTED,BG).pack(anchor='w',padx=12,pady=(0,6))
        self.play_button=self.button(panel,'JOUER',self.play_mode,True)
        self.play_button.config(font=(self.display_font,17),pady=10)
        self.play_button.pack(fill='x',padx=18,pady=(10,9))
        self.mode_hint=self.label(panel,'',9,MUTED,PAPER,wraplength=250)
        self.mode_hint.pack(anchor='w',padx=18,pady=(0,6))
        self.refresh_mode()

    def refresh_mode(self):
        base=self.mode.get()=='base'
        self.play_button.config(text='JOUER • BASE' if base else 'JOUER • KOTO')
        self.mode_hint.config(text='Sans addon KOTO actif.' if base else 'Protection expérimentale des profils Steam en session KOTO.')

    def play_mode(self):
        if self.mode.get()=='base':self.launch_base()
        else:self.launch()

    def updates(self):
        self.reset();self.page='updates'
        self.heading('Mises à jour','Canal officiel SCO • Version installée '+VERSION)
        for title,detail in [
            ('Interface KOTO','Nouvelle navigation, identité rouge et or et artwork local de Steam.'),
            ('Stabilité','Diagnostic de cadence optimisé, ping asynchrone, restauration du profil vidéo.'),
            ('Profils Steam','Protection expérimentale en session KOTO. Aucun patch disque de NSUNSC.exe.')]:
            row=tk.Frame(self.body,bg=PAPER);row.pack(fill='x',pady=(0,8))
            self.label(row,title,12,GOLD,PAPER).pack(anchor='w',padx=14,pady=(7,0))
            self.label(row,detail,10,INK,PAPER,wraplength=640).pack(anchor='w',padx=14,pady=(0,8))
        actions=tk.Frame(self.body,bg=BG);actions.pack(anchor='w',pady=8)
        self.button(actions,'Vérifier les mises à jour',self.check_update,True).pack(side='left')
        if self.pending:
            self.button(actions,'Installer '+self.pending[1]['version'],self.apply_update).pack(side='left',padx=6)
            notes=self.pending[1].get('notes','')
            self.label(self.body,notes[:240]+('…' if len(notes)>240 else ''),10,MUTED,wraplength=680).pack(anchor='w')
        self.button(self.body,'Version précédente',self.restore_previous,compact=True).pack(anchor='w',pady=4)

    def options(self):
        self.reset();self.page='options'
        self.heading('Options','Les réglages KOTO sont indépendants du mode de base.')
        for title,detail,var,action in [
            ('Synchronisation verticale','Profil vidéo appliqué au lancement KOTO.',self.sync,self.save_sync),
            ('Souris libre entre les écrans','Option du HUD KOTO.',self.free_mouse,self.save_features),
            ('Continuer en arrière-plan','Addon natif expérimental.',self.background,self.save_features),
            ('Protection des profils Steam','Expérimentale, uniquement durant la session KOTO.',self.profile_guard,self.save_features)]:
            row=tk.Frame(self.body,bg=PAPER);row.pack(fill='x',pady=(0,8))
            tk.Checkbutton(row,text=title,variable=var,command=action,bg=PAPER,fg=INK,selectcolor=BG,activebackground=PAPER,activeforeground=GOLD,font=('Segoe UI',11,'bold'),cursor='hand2').pack(anchor='w',padx=12,pady=(5,0))
            self.label(row,detail,10,MUTED,PAPER).pack(anchor='w',padx=36,pady=(0,7))
        self.label(self.body,'HUD : FPS, ping, ms/image et retard des commandes si mesuré.',10,MUTED,wraplength=700).pack(anchor='w',pady=5)
        self.label(self.body,'Module natif : ReShade 6.8.0 avec extensions requis.',10,MUTED).pack(anchor='w')

    def diagnostics_page(self):
        self.reset();self.page='diagnostics'
        self.heading('Diagnostics','Mesures, journaux et restauration du mode original.')
        for title,detail,action in [
            ('Ouvrir les journaux','Consulter les diagnostics locaux.',self.open_diagnostics),
            ('Mesurer le jeu de base','Session sans HUD KOTO ni protection active.',lambda:self.launch_base(measure=True)),
            ('Restaurer sans lancer','Réinitialise les éléments KOTO quand le jeu est fermé.',self.recover_base)]:
            row=tk.Frame(self.body,bg=PAPER);row.pack(fill='x',pady=(0,12))
            self.button(row,title,action).pack(side='right',padx=12,pady=10)
            self.label(row,detail,10,MUTED,PAPER,wraplength=330).pack(side='left',padx=14,pady=12)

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
        for geometry in ['980x660','780x620']:
            app.geometry(geometry)
            for name in ['home','updates','options','diagnostics_page']:
                getattr(app,name)();app.update_idletasks()
                if name=='home':
                    hero=next(c for c in app.body.winfo_children() if isinstance(c,HeroArtwork))
                    hero.cancel();hero.draw();app.update_idletasks()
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
