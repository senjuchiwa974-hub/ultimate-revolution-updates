"""Small explicit repair/restore UI; game changes require clicking Apply."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from profile_fix import repair, identify
from diagnostic_runner import DEFAULT_EXE
from sco_probe_manager import prepare_steam_launch


def main():
    app = tk.Tk()
    app.title('SCO — Correctif expérimental des profils Steam')
    app.geometry('700x370')
    app.minsize(650,370)
    root = tk.Frame(app,padx=22,pady=18)
    root.pack(fill='both',expand=True)
    try:
        initial = prepare_steam_launch(DEFAULT_EXE)
    except (OSError,ValueError,RuntimeError):
        initial = DEFAULT_EXE
    selected = tk.StringVar(value=str(initial))
    status = tk.StringVar(value='Ferme le jeu avant de continuer.')
    tk.Label(root,text='Crash NSUNSC.exe + 0x10BAD24',font=('Segoe UI',15,'bold')).pack(anchor='w')
    tk.Label(root,text='Remplace la copie fixe du pseudo Steam par une copie bornée.\nModifie NSUNSC.exe et conserve une sauvegarde complète.\nCorrectif testé sur pages mémoire protégées ; validation en jeu encore nécessaire.',justify='left',wraplength=625).pack(anchor='w',pady=12)
    tk.Entry(root,textvariable=selected).pack(fill='x',pady=4)
    def select():
        path = filedialog.askopenfilename(title='Sélectionner NSUNSC.exe',filetypes=[('Storm Connections','NSUNSC.exe')])
        if path:
            selected.set(path)
    tk.Button(root,text='Choisir NSUNSC.exe',command=select).pack(anchor='w')
    actions = tk.Frame(root)
    actions.pack(anchor='w',pady=14)
    def run(restore=False):
        try:
            result = repair(Path(selected.get()),restore=restore)
            text = ('Original restauré.' if restore else 'Correctif présent. Lance le jeu depuis Steam ou le launcher compatible fourni.')
            status.set(text)
            messagebox.showinfo('SCO',text)
        except (OSError,ValueError,RuntimeError) as error:
            status.set(str(error))
            messagebox.showerror('SCO — aucun remplacement effectué',str(error))
    tk.Button(actions,text='Appliquer avec sauvegarde',command=run).pack(side='left',padx=(0,12))
    tk.Button(actions,text='Restaurer l’original',command=lambda:run(True)).pack(side='left')
    tk.Label(root,textvariable=status,justify='left',wraplength=625).pack(anchor='w')
    app.mainloop()


if __name__ == '__main__':
    main()
