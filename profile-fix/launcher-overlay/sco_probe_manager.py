"""Development launcher for passive or internal scheduler modules.

No external process writes. The scheduler module installs its own forwarding hooks.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import re
from diagnostics import STEAM_APP_ID, STEAM_URI

from profile_fix import PATCHED_SHA256

GAME_SHA256='cecf0405b5ac00b9b9c95e8ff594bde5f8543413b6308f74991c701218b20d1e'
GAME_HASHES=(GAME_SHA256,PATCHED_SHA256)
MODULE_NAME='xinput9_1_0.dll'
RECEIPT='sco-passive-probe.json'

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def game_running():
    from probe_windows import WindowsReader,PROCESSENTRY32W,decode_wide
    reader=WindowsReader()
    with reader.snapshot(2,0) as handle:
        entry=PROCESSENTRY32W();entry.dwSize=ctypes.sizeof(entry)
        found=reader.api.Process32FirstW(handle,ctypes.byref(entry))
        while found:
            if decode_wide(entry.szExeFile).casefold()=='nsunsc.exe':return True
            found=reader.api.Process32NextW(handle,ctypes.byref(entry))
        if ctypes.get_last_error()!=18:raise ctypes.WinError(ctypes.get_last_error())
    return False

def checked_game(executable,running):
    executable=Path(executable).resolve(strict=True)
    if executable.name.casefold()!='nsunsc.exe' or sha(executable) not in GAME_HASHES:
        raise ValueError('Version du jeu non reconnue : aucune installation.')
    if running():raise RuntimeError('Ferme Connections avant de modifier le module.')
    return executable.parent

def install_probe(executable,source,module_sha256,running=game_running,*,mode='passive',capture_protocol=1):
    kinds={'passive':'sco_passive_probe','scheduler':'sco_internal_scheduler_observer'}
    if mode not in kinds:raise ValueError('Mode du module inconnu.')
    if capture_protocol not in (1,2) or (capture_protocol==2 and mode!='scheduler'):
        raise ValueError('Protocole de capture incompatible.')
    root=checked_game(executable,running);source=Path(source).resolve(strict=True)
    if len(module_sha256)!=64 or sha(source)!=module_sha256:raise ValueError('Empreinte du module incorrecte.')
    target=root/MODULE_NAME;receipt=root/RECEIPT
    if target.exists() or receipt.exists():raise FileExistsError('Une DLL ou un reçu existe déjà ; aucun écrasement.')
    fd,tmp=tempfile.mkstemp(prefix='sco-passive-',suffix='.tmp',dir=root);os.close(fd);tmp=Path(tmp)
    placed=False;owned_receipt=False
    try:
        shutil.copyfile(source,tmp)
        if sha(tmp)!=module_sha256:raise ValueError('Copie du module invalide.')
        if running():raise RuntimeError('Le jeu vient de démarrer : installation annulée.')
        # A hard link creates a new name atomically and refuses existing files.
        os.link(tmp,target);placed=True
        with receipt.open('x',encoding='utf-8') as f:
            owned_receipt=True
            json.dump({'kind':kinds[mode],'module':MODULE_NAME,'sha256':module_sha256,
                       'game_sha256':GAME_SHA256,'capture_protocol':capture_protocol,'rollback_enabled':False},f,indent=2)
        return {'installed':True,'module':str(target),'mode':mode,'rollback_enabled':False}
    except Exception:
        if placed and target.exists() and sha(target)==module_sha256:target.unlink()
        if owned_receipt and receipt.exists():receipt.unlink()
        raise
    finally:tmp.unlink(missing_ok=True)

def remove_probe(executable,running=game_running):
    root=checked_game(executable,running);target=root/MODULE_NAME;receipt=root/RECEIPT
    data=json.loads(receipt.read_text(encoding='utf-8'))
    if data.get('kind') not in ('sco_passive_probe','sco_internal_scheduler_observer') or data.get('module')!=MODULE_NAME or data.get('game_sha256')!=GAME_SHA256:
        raise ValueError('Reçu du module invalide.')
    if not target.is_file() or sha(target)!=data.get('sha256'):raise ValueError('Le module a changé ; retrait refusé.')
    if running():raise RuntimeError('Le jeu vient de démarrer ; retrait annulé.')
    target.unlink();receipt.unlink()
    return {'removed':True}

def prepare_steam_launch(selected, *, explicit=False):
    """Use Steam's registered install even if the diagnostic path points elsewhere."""
    import winreg
    key_path = rf'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App {STEAM_APP_ID}'
    executable = Path(selected)
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0,
                                winreg.KEY_READ | view) as key:
                location, _ = winreg.QueryValueEx(key, 'InstallLocation')
        except FileNotFoundError:
            continue
        candidate = Path(location) / 'NSUNSC.exe'
        if candidate.is_file():
            if explicit and candidate.resolve() != executable.resolve():
                raise ValueError("Le fichier choisi doit correspondre à l’installation Steam active.")
            executable = candidate
            break
    if (executable.parent / RECEIPT).is_file():
        remove_probe(executable)
    return executable


def request_scheduler_capture(executable):
    from probe_windows import WindowsReader
    executable=Path(executable).resolve(strict=True)
    if executable.name.casefold()!='nsunsc.exe' or sha(executable) not in GAME_HASHES:
        raise ValueError('Jeu inconnu.')
    receipt=json.loads((executable.parent/RECEIPT).read_text(encoding='utf-8'))
    if (receipt.get('kind')!='sco_internal_scheduler_observer' or receipt.get('module')!=MODULE_NAME or
        receipt.get('game_sha256')!=GAME_SHA256 or sha(executable.parent/MODULE_NAME)!=receipt.get('sha256')):
        raise ValueError('Le module ordonnanceur vérifié doit être installé.')
    reader=WindowsReader()
    try:
        pid=reader.find_game()
        if Path(reader.open(pid)).resolve()!=executable:raise ValueError('Autre installation en cours.')
        folder=Path(os.environ['LOCALAPPDATA'])/'SCOKotoEdition'/'diagnostics'
        folder.mkdir(parents=True,exist_ok=True)
        request=folder/f'scheduler-request-{pid}.txt'
        protocol=receipt.get('capture_protocol',1)
        suffix=''
        if protocol==1:
            with request.open('xb') as stream:stream.write(b'SCO scheduler observation v1\n')
        elif protocol==2:
            previous=0
            if request.exists():
                prior=request.read_bytes()
                match=re.fullmatch(rb'SCO scheduler observation v2 ([1-9][0-9]{0,18}) ([1-3])\n',prior)
                if not match:raise ValueError('Marqueur de capture inconnu ; remplacement refusé.')
                previous=int(match[1])
                if not (folder/f'scheduler-observation-{pid}-{previous}.json').is_file():
                    raise RuntimeError('La capture précédente est encore en cours.')
            capture_id=max(time.time_ns(),previous+1)
            if capture_id>2**63-1:raise ValueError('Identifiant de capture hors limites.')
            fd,tmp=tempfile.mkstemp(prefix='scheduler-request-',suffix='.tmp',dir=folder)
            try:
                with os.fdopen(fd,'wb') as stream:
                    stream.write(f'SCO scheduler observation v2 {capture_id} 2\n'.encode('ascii'))
                os.replace(tmp,request)
            finally:Path(tmp).unlink(missing_ok=True)
            suffix=f'-{capture_id}'
        else:raise ValueError('Protocole de capture inconnu.')
        return {'pid':pid,'request':str(request),'report':str(folder/f'scheduler-observation-{pid}{suffix}.json'),'rollback_enabled':False}
    finally:reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--game',required=True,type=Path)
    p.add_argument('--scheduler-observer',action='store_true');p.add_argument('--capture-scheduler',action='store_true')
    p.add_argument('--capture-protocol',type=int,choices=(1,2),default=1)
    p.add_argument('--remove',action='store_true');p.add_argument('--module',type=Path);p.add_argument('--sha256');p.add_argument('--launch',action='store_true')
    a=p.parse_args()
    if a.capture_scheduler:
        print(request_scheduler_capture(a.game));return
    if a.remove:result=remove_probe(a.game)
    else:
        if not a.module or not a.sha256:p.error('--module and --sha256 required')
        result=install_probe(a.game,a.module,a.sha256,mode='scheduler' if a.scheduler_observer else 'passive',capture_protocol=a.capture_protocol)
    print(json.dumps(result))
    if a.launch:os.startfile(STEAM_URI)

if __name__=='__main__':main()
