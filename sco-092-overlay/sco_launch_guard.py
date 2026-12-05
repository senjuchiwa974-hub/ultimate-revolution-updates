"""Guard the Steam executable and keep known Koto HUD files out of base mode.

This module never writes to or replaces NSUNSC.exe. Unknown addons are never removed.
"""
from pathlib import Path
from hashlib import file_digest

ORIGINAL_SHA256 = 'cecf0405b5ac00b9b9c95e8ff594bde5f8543413b6308f74991c701218b20d1e'
OLD_DISK_FIX_SHA256 = '0bbe3eb335bf5593bbc4d6d522495f06603e363b13413f20629ff85b3f8e7be0'
OWNED_ADDON_SHA256 = frozenset({
    '15700e7e35ec0e099a5437dc93ceb5be68111aed30e96914262d3815ef629c1d',
    '6eb7b316fca91036f4e1ef8176781988427bb75fbc4e33b25248df698fbbb7d0',
    '66b71fc4f8b6a55685980a6b3f0af6c229eca7439b7f09ad4ee8fc2110faa1f8',
})


def digest(path):
    with Path(path).open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def guard_game(executable, *, koto=False, running=lambda: False):
    """Read only: block the legacy disk patch and never switch a running game."""
    if running():
        raise RuntimeError('Ferme Connections avant de changer de mode.')
    executable = Path(executable).resolve(strict=True)
    if not executable.is_file() or executable.name.casefold() != 'nsunsc.exe':
        raise ValueError('Installation Steam de Connections introuvable.')
    value = digest(executable)
    if value == OLD_DISK_FIX_SHA256:
        raise ValueError('Ancien correctif des profils detecte dans NSUNSC.exe. Restaure les fichiers officiels avec Steam avant de continuer. Aucun fichier du jeu modifie par le launcher.')
    if koto and value != ORIGINAL_SHA256:
        raise ValueError('Version de Connections inconnue : Koto Edition non activee. Le jeu de base reste disponible via Steam.')
    return value


def owned_addon_shas():
    bundled = Path(__file__).parent / 'assets' / 'hud' / 'KotoHud.addon64'
    return OWNED_ADDON_SHA256 | ({digest(bundled)} if bundled.is_file() else set())


def disable_koto_hud(executable, *, running=lambda: False):
    """Remove only an unchanged, recognized Koto addon (reinstalled from assets).

    Third-party ReShade and unknown addons remain untouched. The base mode will
    refuse to claim it is clean if a file with Koto's name is not recognized.
    """
    if running():
        raise RuntimeError('Ferme Connections avant de changer de mode.')
    target = Path(executable).parent / 'KotoHud.addon64'
    if not target.exists() and not target.is_symlink():
        return False
    if target.is_symlink() or not target.is_file() or digest(target) not in owned_addon_shas():
        raise ValueError('Addon Koto inconnu : aucun fichier supprime. Verifie le dossier du jeu ; le lancement direct Steam reste disponible.')
    if running():
        raise RuntimeError('Connections vient de demarrer : le module Koto est conserve.')
    if digest(target) not in owned_addon_shas():
        raise ValueError('Addon Koto modifie pendant la verification : retrait annule.')
    target.unlink()
    return True
