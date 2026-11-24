"""Package audited companion sources without reading host profiles or user data."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import zipfile

DESKTOP = Path(__file__).resolve().parents[1]
SHARED = DESKTOP / 'integrations/shared'


def obsidian_files(folder):
    """The files Obsidian loads, made of the parts both companions share and its own."""
    parts = [SHARED / 'strings.js', SHARED / 'bridge.js', SHARED / 'panel.js', folder / 'plugin.source.js']
    exported = "if (typeof module !== 'undefined') module.exports ="
    main = '/* Made by tools/package_companions.py from integrations/shared and plugin.source.js: change those. */\n'
    for part in parts:
        text = part.read_text('utf8').replace("'use strict';\n", '', 1)
        if part.parent == SHARED:  # within one file they need not be handed on
            text = '\n'.join(line for line in text.split('\n') if not line.startswith(exported))
        main += text.rstrip('\n') + '\n'
    styles = (folder / 'styles.source.css').read_text('utf8') + (SHARED / 'panel.css').read_text('utf8')
    return {'main.js': main.replace('*/\n', "*/\n'use strict';\n", 1), 'styles.css': styles}


def build():
    """Write the files Obsidian loads into its folder (integrations/obsidian/memorive-companion)."""
    folder = DESKTOP / 'integrations/obsidian/memorive-companion'
    for name, text in obsidian_files(folder).items():
        (folder / name).write_text(text, encoding='utf8', newline='\r\n' if name.endswith('.js') else '\n')


def package(output):
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    root = DESKTOP / 'integrations'
    obsidian = root / 'obsidian/memorive-companion'
    zotero = root / 'zotero/memorive-companion'
    for name, text in obsidian_files(obsidian).items():
        if text != (obsidian / name).read_text('utf8'):
            raise ValueError('OBSIDIAN_BUNDLE_DIFFERS_FROM_SOURCE')
    for folder in ('obsidian', 'zotero', 'developer', 'skills'):
        shutil.copytree(root / folder, output / folder)
    for name in ('strings.js', 'bridge.js', 'panel.js', 'panel.css'):
        shutil.copyfile(SHARED / name, output / 'zotero/memorive-companion' / name)
    for name in ('README.md', 'README.en.md', 'README.ja.md', 'NOTICE.md'):
        shutil.copyfile(root / name, output / name)
    for folder in (output / 'obsidian/memorive-companion', output / 'zotero/memorive-companion'):
        shutil.copyfile(DESKTOP / 'LICENSE', folder / 'LICENSE')
        shutil.copyfile(root / 'NOTICE.md', folder / 'NOTICE.md')
    archives = [
        ('memorive-obsidian-companion.zip', output / 'obsidian',
         ['memorive-companion/' + n for n in ('main.js', 'manifest.json', 'styles.css', 'LICENSE', 'NOTICE.md')]),
        ('zotero/memorive-companion.xpi', output / 'zotero/memorive-companion',
         ['bootstrap.js', 'main.js', 'manifest.json', 'preferences.js', 'preferences.xhtml', 'strings.js', 'bridge.js', 'panel.js', 'panel.css', 'style.css',
          'icon.svg', *('locale/' + language + '/memorive.ftl' for language in ('en-US', 'zh-CN', 'ja-JP')), 'LICENSE', 'NOTICE.md']),
    ]
    for name, base, names in archives:
        with zipfile.ZipFile(output / name, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
            for member in names:
                info = zipfile.ZipInfo(member, (2026, 9, 26, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, (base / member).read_bytes())
    rows = [{'path': p.relative_to(output).as_posix(),
             'sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'bytes': p.stat().st_size}
            for p in sorted(output.rglob('*')) if p.is_file()]
    version = json.loads((obsidian / 'manifest.json').read_text('utf8'))['version']
    if version != json.loads((zotero / 'manifest.json').read_text('utf8'))['version']:
        raise ValueError('COMPANION_VERSIONS_DIFFER')
    (output / 'package-manifest.json').write_text(json.dumps({'version': version, 'files': rows}, indent=2) + '\n', encoding='utf8')
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument('--output', type=Path, help='a new folder for the packages')
    what.add_argument('--build', action='store_true', help='make the files Obsidian loads again, after a change of their sources')
    args = parser.parse_args()
    if args.build:
        build()
    else:
        print(json.dumps({'files': len(package(args.output)), 'output': str(args.output)}))
