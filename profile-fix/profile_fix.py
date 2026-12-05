"""Reversible, exact-build repair of Connections' 32-byte Steam-name overread.

This changes NSUNSC.exe on disk only while the game is stopped. No injection,
process memory writes, networking changes, or catch-all exception handler.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from contextlib import contextmanager

MANIFEST = json.loads((Path(__file__).with_name('patch_manifest.json')).read_text())
ORIGINAL_SHA256 = MANIFEST['original_sha256']
PATCHED_SHA256 = MANIFEST['patched_sha256']
BACKUP_SUFFIX = '.sco-profile-original.bak'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def transform(data, reverse=False):
    expected = PATCHED_SHA256 if reverse else ORIGINAL_SHA256
    target = ORIGINAL_SHA256 if reverse else PATCHED_SHA256
    if len(data) != MANIFEST['size'] or digest(data) != expected:
        raise ValueError('Version de NSUNSC.exe non reconnue. Aucun changement autorisé.')
    result = bytearray(data)
    for key in ('code', 'pdata'):
        offset = MANIFEST[key+'_offset']
        old = bytes.fromhex(MANIFEST[('new_' if reverse else 'old_')+key+'_hex'])
        new = bytes.fromhex(MANIFEST[('old_' if reverse else 'new_')+key+'_hex'])
        if data[offset:offset+len(old)] != old:
            raise ValueError('Instructions ou table de déroulement inattendues.')
        result[offset:offset+len(old)] = new
    result = bytes(result)
    if digest(result) != target:
        raise ValueError('Le résultat ne correspond pas au correctif vérifié.')
    return result


def _running():
    # Reuse the launcher process enumeration; it needs no elevation or VM_WRITE.
    from sco_probe_manager import game_running
    return game_running()


def identify(path):
    path = Path(path)
    if path.name.casefold() != 'nsunsc.exe' or path.is_symlink() or not path.is_file():
        raise ValueError('Sélectionne le fichier NSUNSC.exe du jeu installé.')
    if path.stat().st_size != MANIFEST['size']:
        return 'unknown'
    value = digest(path.read_bytes())
    return 'original' if value == ORIGINAL_SHA256 else 'patched' if value == PATCHED_SHA256 else 'unknown'


@contextmanager
def _lock(path):
    lock = path.with_name(path.name+'.sco-profilefix.lock')
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise RuntimeError('Une réparation est déjà en cours (fichier de verrou présent).')
    try:
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)


def repair(path, restore=False, running=None):
    running = _running if running is None else running
    path = Path(path).absolute()
    if running():
        raise RuntimeError('Ferme Connections avant de réparer ou restaurer le fichier.')
    state = identify(path)
    if state == 'unknown':
        raise ValueError('Cette version du jeu n’est pas prise en charge : aucun fichier modifié.')
    backup = path.with_name(path.name+BACKUP_SUFFIX)
    with _lock(path):
        data = path.read_bytes()
        if restore and digest(data) == ORIGINAL_SHA256:
            return {'state':'already_original','changed':False}
        if not restore and digest(data) == PATCHED_SHA256:
            return {'state':'already_patched','changed':False}
        output = transform(data, reverse=restore)
        if backup.is_symlink():
            raise ValueError('Sauvegarde sous forme de lien : réparation refusée.')
        if backup.exists():
            if digest(backup.read_bytes()) != ORIGINAL_SHA256:
                raise ValueError('La sauvegarde existante est différente : arrêt sans écrasement.')
        elif restore:
            raise ValueError('Sauvegarde originale introuvable. Utilise la vérification des fichiers Steam pour restaurer le jeu.')
        else:
            owned = False
            try:
                with backup.open('xb') as stream:
                    owned = True
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
            except BaseException:
                if owned:
                    backup.unlink(missing_ok=True)
                raise
        if digest(backup.read_bytes()) != ORIGINAL_SHA256:
            raise ValueError('Vérification de la sauvegarde échouée. Original conservé.')
        fd, filename = tempfile.mkstemp(prefix='sco-profilefix-',suffix='.tmp',dir=path.parent)
        temporary = Path(filename)
        try:
            with os.fdopen(fd,'wb') as stream:
                stream.write(output)
                stream.flush()
                os.fsync(stream.fileno())
            shutil.copymode(path,temporary)
            if running():
                raise RuntimeError('Le jeu vient de démarrer. Remplacement annulé.')
            if path.is_symlink() or digest(path.read_bytes()) != digest(data):
                raise RuntimeError('Le fichier du jeu a changé pendant la réparation. Remplacement annulé.')
            os.replace(temporary,path)
        finally:
            temporary.unlink(missing_ok=True)
    return {'state':'restored' if restore else 'patched','changed':True,
            'sha256':digest(output),'backup':str(backup)}
