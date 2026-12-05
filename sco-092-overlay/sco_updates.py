"""Signed, versioned launcher updates. Never writes to a game installation."""
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import urllib.request
import urllib.parse
import zipfile
from contextlib import contextmanager
from functools import wraps
from sco_config import PRODUCT_ID, ENTRY, REPOSITORY

MAX_MANIFEST = 2 * 1024 * 1024
MAX_PACKAGE = 512 * 1024 * 1024
MAX_UNPACKED = 1024 * 1024 * 1024
class UpdateError(ValueError): pass

@contextmanager
def update_lock(root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    with (root/'.update.lock').open('a+b') as handle:
        handle.seek(0,2)
        if handle.tell()==0:handle.write(b'0');handle.flush()
        handle.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as error:raise UpdateError('Une autre mise à jour est déjà en cours.') from error
        try:yield
        finally:
            handle.seek(0)
            if os.name=='nt':msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle.fileno(),fcntl.LOCK_UN)

def serialized(fn):
    @wraps(fn)
    def wrapped(root,*args,**kwargs):
        with update_lock(root):return fn(root,*args,**kwargs)
    return wrapped

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')

def safe_path(name):
    if not isinstance(name, str) or not name or len(name) > 220 or '\\' in name:
        raise UpdateError('Chemin de paquet invalide.')
    path = PurePosixPath(name)
    if path.is_absolute() or str(path) != name or any(
        part in ('.', '..') or part.endswith((' ', '.')) or
        re.search(r'[<>:"|?*\x00-\x1f]', part) or
        part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(10)),*(f'LPT{i}' for i in range(10))}
        for part in path.parts):
        raise UpdateError('Chemin de paquet interdit.')
    return name

def integer(value, low, high):
    return type(value) is int and low <= value <= high

def package_url(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme != 'https' or p.netloc != 'github.com' or not p.path.startswith(f'/{REPOSITORY}/releases/download/') or p.query or p.fragment:
        raise UpdateError('Adresse de paquet non autorisée.')
    return url

def verify_manifest(raw, key):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if len(raw) > MAX_MANIFEST: raise UpdateError('Manifeste trop volumineux.')
    try:
        envelope = json.loads(raw)
        manifest = envelope['manifest']
        Ed25519PublicKey.from_public_bytes(key).verify(
            base64.b64decode(envelope['signature'], validate=True), canonical(manifest))
    except Exception as error:
        raise UpdateError('Signature de mise à jour invalide.') from error
    if manifest.get('schema') != 1 or manifest.get('product') != PRODUCT_ID or manifest.get('channel') != 'stable':
        raise UpdateError('Ce paquet ne concerne pas SCO KOTO EDITION stable.')
    if not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}', manifest.get('version','')) or not integer(manifest.get('sequence'), 1, 2**31-1):
        raise UpdateError('Version invalide.')
    if manifest.get('entry') != ENTRY: raise UpdateError('Point d’entrée invalide.')
    package_url(manifest.get('url',''))
    if not integer(manifest.get('size'),1,MAX_PACKAGE) or not re.fullmatch('[a-f0-9]{64}',manifest.get('sha256','')):
        raise UpdateError('Empreinte de paquet invalide.')
    files = manifest.get('files')
    if not isinstance(files, list) or not 1 <= len(files) <= 4096: raise UpdateError('Liste de fichiers invalide.')
    names=set(); total=0
    for f in files:
        name=safe_path(f['path'])
        if name.casefold() in names or name.casefold() in ('release.json',): raise UpdateError('Fichier dupliqué ou réservé.')
        names.add(name.casefold())
        if not integer(f.get('size'),0,MAX_UNPACKED) or not re.fullmatch('[a-f0-9]{64}',f.get('sha256','')):
            raise UpdateError('Fichier sans empreinte valide.')
        total+=f['size']
    if total > MAX_UNPACKED or ENTRY.casefold() not in names: raise UpdateError('Contenu de paquet invalide.')
    return manifest

def fetch(url, limit, destination=None):
    if urllib.parse.urlsplit(url).scheme != 'https': raise UpdateError('HTTPS requis.')
    class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if urllib.parse.urlsplit(newurl).scheme != 'https': raise UpdateError('Redirection non sécurisée.')
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    request=urllib.request.Request(url, headers={'User-Agent':'SCO-KOTO-Launcher/0.5'})
    with urllib.request.build_opener(HTTPSRedirect()).open(request,timeout=30) as response:
        if destination is None:
            data=response.read(limit+1)
            if len(data)>limit: raise UpdateError('Réponse trop volumineuse.')
            return data
        count=0
        with Path(destination).open('xb') as output:
            while chunk:=response.read(1024*1024):
                count+=len(chunk)
                if count>limit: raise UpdateError('Téléchargement trop volumineux.')
                output.write(chunk)

def digest(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def atomic_json(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.state-', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(canonical(value));f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def state(root):
    p=Path(root)/'active.json'
    return json.loads(p.read_bytes()) if p.exists() else {'current':None,'previous':None,'highest_sequence':0}

def verify_install(folder, key):
    folder=Path(folder)
    m=verify_manifest((folder/'release.json').read_bytes(),key)
    for f in m['files']:
        p=folder/f['path']
        if not p.resolve().is_relative_to(folder.resolve()) or p.is_symlink() or not p.is_file() or p.stat().st_size!=f['size'] or digest(p)!=f['sha256']:
            raise UpdateError('Installation modifiée ou incomplète : '+f['path'])
    return m

@serialized
def install(root, archive, raw, key):
    root=Path(root); m=verify_manifest(raw,key); old=state(root)
    if m['sequence']<=old['highest_sequence']: raise UpdateError('Version déjà installée ou antérieure.')
    archive=Path(archive)
    if archive.stat().st_size!=m['size'] or digest(archive)!=m['sha256']: raise UpdateError('Paquet incomplet ou corrompu.')
    versions=root/'versions';versions.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix='.staging-',dir=versions))
    try:
        expected={f['path']:f for f in m['files']};seen=set()
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                if entry.is_dir():
                    safe_path(entry.filename.rstrip('/'));continue
                name=safe_path(entry.filename)
                kind=stat.S_IFMT(entry.external_attr>>16)
                if kind not in (0,stat.S_IFREG) or name in seen or name not in expected: raise UpdateError('Entrée ZIP inattendue.')
                seen.add(name); meta=expected[name]
                if entry.file_size!=meta['size'] or entry.flag_bits & 1: raise UpdateError('Taille ZIP invalide.')
                target=staging/name;target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(entry) as src,target.open('xb') as dst: shutil.copyfileobj(src,dst,1024*1024)
                if digest(target)!=meta['sha256']: raise UpdateError('Empreinte de fichier incorrecte.')
        if seen!=set(expected): raise UpdateError('Fichiers manquants.')
        (staging/'release.json').write_bytes(raw)
        name=f"{m['version']}-{m['sha256'][:12]}"
        target=versions/name
        if target.exists():
            verify_install(target,key)
        else: os.replace(staging,target)
        # A failed state switch keeps the currently running release intact.
        atomic_json(root/'active.json',{'current':name,'previous':old['current'],'highest_sequence':m['sequence']})
        return m
    finally:
        if staging.exists(): shutil.rmtree(staging)

def selected_folder(root, name):
    if not isinstance(name,str) or not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}-[a-f0-9]{12}',name):
        raise UpdateError('Version active invalide.')
    root=Path(root).resolve();folder=root/'versions'/name
    if not folder.resolve().is_relative_to(root/'versions'): raise UpdateError('Dossier de version invalide.')
    return folder

@serialized
def previous(root,key):
    s=state(root);folder=selected_folder(root,s.get('previous'))
    m=verify_install(folder,key)
    atomic_json(Path(root)/'active.json',dict(current=s['previous'],previous=s['current'],highest_sequence=s['highest_sequence']))
    return m
