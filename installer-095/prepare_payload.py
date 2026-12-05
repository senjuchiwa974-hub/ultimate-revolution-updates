import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from sco_config import public_key
from sco_updates import install, state, verify_install, selected_folder
root=Path.cwd().parent.parent
payload=root/'payload'
raw=(root/'downloads/sco-koto-latest.json').read_bytes()
m=install(payload,root/'downloads/sco-koto-package.zip',raw,public_key())
assert (m['version'],m['sequence'])==('0.9.5',13)
active=state(payload)
assert active['highest_sequence']==13 and active['previous'] is None
assert verify_install(selected_folder(payload,active['current']),public_key())==m
(payload/'.update.lock').unlink(missing_ok=True)
print('Verified signed launcher bundle.')
