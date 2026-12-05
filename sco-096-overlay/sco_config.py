from pathlib import Path
import json

PRODUCT = 'SCO KOTO EDITION'
PRODUCT_ID = 'sco-koto-edition'
VERSION = '0.9.6'
SEQUENCE = 14
REPOSITORY = 'senjuchiwa974-hub/ultimate-revolution-updates'
FEED_URL = f'https://github.com/{REPOSITORY}/releases/download/sco-koto-stable/sco-koto-latest.json'
ENTRY = 'SCO-KOTO.exe'

def public_key():
    return bytes.fromhex(json.loads((Path(__file__).parent / 'assets/update-trust.json').read_text())['public_key'])
