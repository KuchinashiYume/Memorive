"""Use the same notice members in portable, full, delta and setup payloads."""
from pathlib import Path
import hashlib, json, shutil

# For the people who build and publish Memorive: they stay in the repository. The help is installed under _internal/help.
OMIT={'documentation-content-review.json','legacy-font-compatibility.json',
      'README_PUBLIC.md','README_PUBLIC.en.md','README_PUBLIC.ja.md',
      'BUILDING.md','PUBLISHING.md','RELEASE_CHECKS.md','RELEASE_NOTES.md','RELEASE_PREPARATION.md'}


def members(source: Path):
    # packaging/licenses is a Python module, not a folder of license texts.
    for path in sorted(source.rglob('*')):
        if (path.is_file() and '__pycache__' not in path.parts
                and path.suffix not in ('.py','.pyc','.pyo') and path.name not in OMIT):
            yield path,path.relative_to(source)


def package(source: Path, destination: Path):
    count=0
    for path,relative in members(source):
        target=destination/relative
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            raise FileExistsError('NOTICE_TARGET_ALREADY_EXISTS')
        shutil.copyfile(path,target);count+=1
    return count


def record_built(app: Path):
    """The programs built from this source (native-origin-review.json, source_family current-source-build) differ
    with every build: their sizes and SHA-256 go into notices/built-files.json once they are all in place."""
    review=json.loads((app/'notices/native-origin-review.json').read_text('utf8'))
    rows=[]
    for row in review['components']:
        if row['source_family']=='current-source-build':
            path=app/row['path']
            rows.append({'path':row['path'],'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    (app/'notices/built-files.json').write_text(json.dumps({'files':rows},indent=2)+'\n',encoding='utf8')
    return len(rows)
