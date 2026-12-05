"""Sign and activate SCO's update on the owner's Windows PC. Never uploads the key."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sco_config import REPOSITORY, VERSION, SEQUENCE, ENTRY, public_key
from sco_publish import build_release
from sco_updates import verify_manifest


def gh(*args):
    return subprocess.run(['gh',*args,'--repo',REPOSITORY],check=True,capture_output=True,text=True).stdout


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--key',type=Path,default=Path('sco-ed25519.pem'))
    args=parser.parse_args()
    key=serialization.load_pem_private_key(args.key.resolve(strict=True).read_bytes(),password=None)
    if not isinstance(key,Ed25519PrivateKey) or key.public_key().public_bytes_raw()!=public_key():
        raise ValueError('La cle ne correspond pas a la signature du launcher. Aucun envoi effectue.')
    tag='sco-koto-v'+VERSION
    with tempfile.TemporaryDirectory(prefix='sco-local-publish-') as folder:
        folder=Path(folder)
        downloaded=folder/'download';downloaded.mkdir()
        gh('release','download',tag,'--pattern','sco-koto-package.zip','--dir',str(downloaded))
        source=folder/'package';source.mkdir()
        with zipfile.ZipFile(downloaded/'sco-koto-package.zip') as archive:
            entries=[i for i in archive.infolist() if not i.is_dir()]
            if len(entries)!=1 or entries[0].filename!=ENTRY or entries[0].file_size>200*1024*1024:
                raise ValueError('Paquet Windows inattendu. Aucun envoi effectue.')
            (source/ENTRY).write_bytes(archive.read(ENTRY))
        stable=folder/'stable';stable.mkdir()
        gh('release','download','sco-koto-stable','--pattern','sco-koto-latest.json','--dir',str(stable))
        current=verify_manifest((stable/'sco-koto-latest.json').read_bytes(),public_key())
        binary_hash=hashlib.sha256((source/ENTRY).read_bytes()).hexdigest()
        if current['version']==VERSION:
            if any(f['path']==ENTRY and f['sha256']==binary_hash for f in current['files']):
                print('Cette version est deja publiee et signee.');return
            raise ValueError('Cette version existe avec un autre binaire. Incrementer la version.')
        if tuple(map(int,current['version'].split('.'))) >= tuple(map(int,VERSION.split('.'))):
            raise ValueError('Une version plus recente est deja active. Aucun envoi effectue.')
        sequence=max(SEQUENCE,current['sequence']+1)
        destination=folder/'signed'
        url=f'https://github.com/{REPOSITORY}/releases/download/{tag}/sco-koto-package.zip'
        notes=('Separation des modes, verification de l'executable Steam et restauration des modules Koto. '
               'Aucun correctif des profils applique au jeu, aucun rollback reseau ajoute.')
        raw=build_release(source,destination,args.key,VERSION,sequence,url,notes)
        gh('release','upload',tag,str(destination/'sco-koto-package.zip'),str(destination/'sco-koto-latest.json'),'--clobber')
        # Activate only after the version-specific package has been uploaded successfully.
        gh('release','upload','sco-koto-stable',str(destination/'sco-koto-latest.json'),'--clobber')
        verification=folder/'verification';verification.mkdir()
        gh('release','download','sco-koto-stable','--pattern','sco-koto-latest.json','--dir',str(verification))
        actual=(verification/'sco-koto-latest.json').read_bytes()
        check=verify_manifest(actual,public_key())
        if actual!=raw or check['sequence']!=sequence:
            raise RuntimeError('Le canal a change pendant la verification. Ne pas republier sans verifier GitHub.')
        print(f'Mise a jour {VERSION} signee et activee, sequence {sequence}.')
        print('La cle privee est restee sur ce PC.')


if __name__=='__main__':
    main()
