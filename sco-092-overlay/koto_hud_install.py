import os
from pathlib import Path
import shutil
import tempfile

from sco_updates import digest


LEGACY_ADDON_SHA = '15700e7e35ec0e099a5437dc93ceb5be68111aed30e96914262d3815ef629c1d'

RUNTIME_SHA = '0cee63f9c9f13f3ac909c5b4903f4dbb4b719a7ab3b4f13b0deaf83c814b94f7'


def prepare_hud(game):
    root = Path(game).parent
    runtimes = (root / 'd3d11.dll', root / 'dxgi.dll')
    if not any(path.is_file() and digest(path) == RUNTIME_SHA for path in runtimes):
        return False
    source = Path(__file__).parent / 'assets' / 'hud' / 'KotoHud.addon64'
    target = root / source.name
    if target.exists():
        previous = digest(target)
        if previous == digest(source):
            return True
        if previous not in (LEGACY_ADDON_SHA, '6eb7b316fca91036f4e1ef8176781988427bb75fbc4e33b25248df698fbbb7d0', '66b71fc4f8b6a55685980a6b3f0af6c229eca7439b7f09ad4ee8fc2110faa1f8'):
            return False
        backup = target.with_suffix('.addon64.previous')
        if not backup.exists():
            shutil.copyfile(target, backup)
        fd, filename = tempfile.mkstemp(prefix='sco-hud-', suffix='.tmp', dir=root)
        try:
            with os.fdopen(fd, 'wb') as out, source.open('rb') as src:
                shutil.copyfileobj(src, out)
            if digest(target) != previous:
                return False
            os.replace(filename, target)
        finally:
            Path(filename).unlink(missing_ok=True)
        return True
    fd, filename = tempfile.mkstemp(prefix='sco-hud-', suffix='.tmp', dir=root)
    try:
        with os.fdopen(fd, 'wb') as out, source.open('rb') as src:
            shutil.copyfileobj(src, out)
        try:
            os.link(filename, target)
        except FileExistsError:
            return digest(target) == digest(source)
    finally:
        Path(filename).unlink(missing_ok=True)
    return True
