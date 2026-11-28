"""The shipped public root certificates and the TLS context built from them, for external metadata and
price downloads and for model API calls. public_roots.pem is Mozilla's root store as packaged by
certifi (public_roots_manifest.json, public_roots_LICENSE); PUBLIC_ROOTS_SHA256 pins it and the build
checks it (tools/build_memorive.py, check_public_roots).
"""
import hashlib
from pathlib import Path
import ssl
import sys

PUBLIC_ROOTS_PATH = ((Path(sys._MEIPASS) / 'source/memorive/platform/public_roots.pem')
    if getattr(sys, 'frozen', False) else Path(__file__).with_name('public_roots.pem'))
PUBLIC_ROOTS_SHA256 = 'bbc7e9c01d7551bb8a159b5dedd989b8ee3ce105aff522b68eb1b01bf854cab0'


def public_metadata_context():
    # Added to the OS roots with strict defaults; never installed system-wide.
    try:
        bundle = PUBLIC_ROOTS_PATH.read_bytes()
    except OSError as error:
        raise ValueError('EXTERNAL_METADATA_PUBLIC_ROOTS_UNAVAILABLE') from error
    if hashlib.sha256(bundle).hexdigest() != PUBLIC_ROOTS_SHA256:
        raise ValueError('EXTERNAL_METADATA_PUBLIC_ROOTS_INTEGRITY')
    context = ssl.create_default_context()
    context.load_verify_locations(cadata=bundle.decode('ascii'))
    return context
