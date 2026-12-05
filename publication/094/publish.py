import base64, hashlib, json, pathlib, subprocess, tempfile, zipfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
P=pathlib.Path
R='senjuchiwa974-hub/ultimate-revolution-updates'
T='sco-koto-v0.9.4'
ST='sco-koto-stable'
M='sco-koto-latest.json'
Z='sco-koto-package.zip'
PRE='sco-koto-v0.9.4-stability-preview-1'
PRE_Z='SCO-KOTO-EDITION-0.9.4-preview-Windows.zip'
PRE_HASH='3de4807690fdf92ae1f5cfda6503b526eb21b1453ab6bd5f6623d05a24bbac06'
OLD_HASH='f79b4eb17c45db737fb6053a36e7fb0d5152f4a5d8f2b9a892cc6648ac5d0d3a'
PUB=Ed25519PublicKey.from_public_bytes(bytes.fromhex('82732a58499cb6ef52359f01d2902195f5f1aae272ca751e3cb48f45d4b48364'))
SIGNED=P('publication/094')/M
def canon(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def digest(x): return hashlib.sha256(x).hexdigest()
def gh(*args): subprocess.run(['gh',*map(str,args),'--repo',R],check=True)
def download(tag,asset,path):
    gh('release','download',tag,'--pattern',asset,'--output',path)
    return path.read_bytes()
def verify(data):
    e=json.loads(data); m=e['manifest']
    PUB.verify(base64.b64decode(e['signature'],validate=True),canon(m))
    assert (m['schema'],m['product'],m['channel'])==(1,'sco-koto-edition','stable')
    return m
notes='Stability Update: asynchronous ping, optimized frame diagnostics, base/KOTO performance comparison, recovery without launching. Experimental Steam profile protection retained; game file unchanged. Live performance validation pending.'
url=f'https://github.com/{R}/releases/download/{T}/{Z}'
with tempfile.TemporaryDirectory() as td:
    root=P(td)
    oldpath=root/M
    old=download(ST,M,oldpath)
    assert digest(old)==OLD_HASH,'Stable changed; stop and review'
    cur=verify(old)
    assert tuple(map(int,cur['version'].split('.')))<(0,9,4)
    seq=max(12,cur['sequence']+1)
    package=root/Z
    if not SIGNED.exists():
        preview=root/PRE_Z
        raw=download(PRE,PRE_Z,preview)
        assert digest(raw)==PRE_HASH
        with zipfile.ZipFile(preview) as z:
            candidates=[x for x in z.namelist() if P(x).name=='SCO-KOTO-0.9.4-preview.exe']
            assert len(candidates)==1
            binary=z.read(candidates[0])
        assert binary[:2]==b'MZ'
        with zipfile.ZipFile(package,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            info=zipfile.ZipInfo('SCO-KOTO.exe',(2026,12,5,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,binary,compresslevel=6)
        archive=package.read_bytes()
        manifest=dict(schema=1,product='sco-koto-edition',channel='stable',version='0.9.4',sequence=seq,entry='SCO-KOTO.exe',url=url,size=len(archive),sha256=digest(archive),files=[dict(path='SCO-KOTO.exe',size=len(binary),sha256=digest(binary))],notes=notes)
        print('PUBLICATION_MANIFEST='+canon(manifest).decode(),flush=True)
        print('CURRENT_STABLE_VERSION='+cur['version']+' SEQUENCE='+str(cur['sequence']),flush=True)
        gh('release','create',T,package,'--target','cc7289da66a1789f707e69f11c183fd7e891f366','--title','SCO KOTO EDITION 0.9.4','--notes',notes,'--prerelease','--latest=false')
    else:
        signed=SIGNED.read_bytes()
        m=verify(signed)
        assert (m['version'],m['sequence'],m['entry'],m['url'])==('0.9.4',seq,'SCO-KOTO.exe',url)
        archive=download(T,Z,package)
        assert len(archive)==m['size'] and digest(archive)==m['sha256']
        with zipfile.ZipFile(package) as z:
            assert z.namelist()==['SCO-KOTO.exe']
            binary=z.read('SCO-KOTO.exe')
        assert m['files']==[dict(path='SCO-KOTO.exe',size=len(binary),sha256=digest(binary))]
        gh('release','upload',T,SIGNED,'--clobber')
        gh('release','edit',T,'--prerelease=false','--latest=false')
        # Recheck exact stable asset just before replacing.
        assert download(ST,M,root/'recheck.json')==old
        try:
            gh('release','upload',ST,SIGNED,'--clobber')
            assert download(ST,M,root/'verify.json')==signed
        except Exception:
            # Restore the signed previous feed if upload or verification fails.
            gh('release','upload',ST,oldpath,'--clobber')
            raise
        print('STABLE_PUBLISHED_SHA256='+digest(signed),flush=True)
