"""Read-only Steam artwork discovery and launcher presentation."""
import os
from pathlib import Path
import tkinter as tk

APP_ID = '1020790'

def steam_roots():
    if os.name == 'nt':
        import winreg
        for hive, key, value in (
            (winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
            (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath'),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    yield Path(winreg.QueryValueEx(handle, value)[0])
            except (OSError, TypeError, ValueError):
                pass
    for name in ('ProgramFiles(x86)', 'ProgramFiles'):
        if os.environ.get(name):
            yield Path(os.environ[name]) / 'Steam'

def find_artwork(roots=None):
    """Prefer the app-specific Steam cache; never modify it or download assets."""
    found = {}
    names = {'hero': ('library_hero.jpg', 'library_hero.png', 'header.jpg'),
             'logo': ('logo.png',)}
    for root in steam_roots() if roots is None else roots:
        cache = Path(root) / 'appcache' / 'librarycache'
        for kind, candidates in names.items():
            if kind in found:
                continue
            for name in candidates:
                for path in (cache / APP_ID / name, cache / (APP_ID + '_' + name)):
                    if path.is_file():
                        found[kind] = path
                        break
                if kind in found:
                    break
    return found

class HeroArtwork(tk.Canvas):
    def __init__(self, parent, art, wordmark):
        super().__init__(parent, bg='#20121d', highlightthickness=0, width=380, height=360)
        self.art = art
        self.wordmark = wordmark
        self.photos = []
        self.job = None
        self.bind('<Configure>', self.schedule)
        self.bind('<Destroy>', self.cancel)
    def cancel(self, event=None):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
    def schedule(self, event=None):
        self.cancel()
        self.job = self.after(80, self.draw)
    def draw(self):
        self.job = None
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10 or h < 10:
            return
        self.delete('all')
        self.photos = []
        self.create_rectangle(0, 0, w, h, fill='#261421', outline='')
        # Original fallback geometry; game artwork is loaded read-only where present.
        for i in range(0, w+150, 42):
            self.create_line(i, 0, i-170, h, fill='#3d2029', width=1)
        self.create_oval(w*.12, h*.05, w*.93, h*.89, outline='#63323d', width=2)
        self.create_oval(w*.23, h*.16, w*.82, h*.78, outline='#4d2934', width=1)
        try:
            from PIL import Image, ImageTk, ImageOps
            if 'hero' in self.art:
                with Image.open(self.art['hero']) as source:
                    img = ImageOps.fit(source.convert('RGB'), (w,h), centering=(.5,.42)).convert('RGBA')
                shade = Image.new('RGBA', (w,h), (15,9,17,0))
                alpha = Image.new('L', (1,h))
                alpha.putdata([int(40+190*(y/max(1,h-1))**2) for y in range(h)])
                shade.putalpha(alpha.resize((w,h)))
                photo=ImageTk.PhotoImage(Image.alpha_composite(img,shade), master=self)
                self.photos.append(photo)
                self.create_image(0,0,image=photo,anchor='nw')
            if 'logo' in self.art:
                with Image.open(self.art['logo']) as source:
                    img = source.convert('RGBA')
                    img.thumbnail((int(w*.75), int(h*.34)))
                    photo=ImageTk.PhotoImage(img,master=self)
                self.photos.append(photo)
                self.create_image(w/2,h*.37,image=photo)
            else:
                self.create_image(w/2,h*.38,image=self.wordmark)
        except (ImportError, OSError, ValueError, tk.TclError):
            # PNG remains usable with Tk alone, without the optional JPEG renderer.
            try:
                photo=tk.PhotoImage(file=str(self.art['logo']),master=self)
                factor=max(1, (photo.width()+int(w*.70)-1)//int(w*.70),
                           (photo.height()+int(h*.32)-1)//int(h*.32))
                photo=photo.subsample(factor,factor)
                self.photos.append(photo)
                self.create_image(w/2,h*.38,image=photo)
            except (KeyError,OSError,ValueError,tk.TclError):
                self.create_image(w/2,h*.38,image=self.wordmark)
        self.create_rectangle(0,0,w,5,fill='#c44349',outline='')
        self.create_rectangle(0,h-98,w,h,fill='#191019',outline='')
        self.create_rectangle(22,h-78,26,h-31,fill='#e3a65f',outline='')
        self.create_text(38,h-77,text='STORM CONNECTIONS',font=('Segoe UI',15,'bold'),fill='#f9e8df',anchor='nw')
        self.create_text(38,h-44,text='ÉDITION COMMUNAUTAIRE  /  TEAM KOTO',font=('Segoe UI',9,'bold'),fill='#e2ae75',anchor='nw')
