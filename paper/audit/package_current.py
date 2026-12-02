"""Package the current working revision; retain historical experiment manifests."""
from pathlib import Path
import hashlib
import json
import zipfile

REV = Path(__file__).resolve().parents[1]
ROOT = REV.parents[2] / 'Project Data Verification/huawei_review/Logistics Planner'
EXCLUDED = {'runs', 'validation', '__pycache__', '.git', '.pytest_cache', '.ipynb_checkpoints'}

def sources():
    return sorted(p for p in ROOT.rglob('*') if p.is_file()
                  and not any(x in EXCLUDED for x in p.relative_to(ROOT).parts)
                  and p.name != 'FILE_MANIFEST.json' and p.suffix != '.pyc')

if __name__ == '__main__':
    manifest = {'package': 'Company Logistics Planner',
                'version': '1.2.1-service-validation',
                'files': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sources()}}
    (ROOT / 'FILE_MANIFEST.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    package = REV.parent / 'Logistics_Planner_Current.zip'
    with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in [*sources(), ROOT / 'FILE_MANIFEST.json']:
            z.write(p, Path('Logistics Planner') / p.relative_to(ROOT))
        # Include evidence alongside the source without modifying historical runs.
        for p in (REV / 'audit').rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc':
                z.write(p, Path('audit') / p.relative_to(REV / 'audit'))
    article = REV.parent / 'Article_Revision_Current.zip'
    with zipfile.ZipFile(article, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in sorted(REV.rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix not in {'.pyc', '.synctex', '.log', '.aux', '.out'}:
                z.write(p, p.relative_to(REV))
    # Verify every packaged source byte against the newly generated manifest.
    with zipfile.ZipFile(package) as z:
        assert z.testzip() is None
        for name, digest in manifest['files'].items():
            assert hashlib.sha256(z.read('Logistics Planner/' + name.replace('\\', '/'))).hexdigest() == digest
    with zipfile.ZipFile(article) as z:
        assert z.testzip() is None
    print(json.dumps({'code_package': str(package), 'article_package': str(article),
                      'source_files_verified': len(manifest['files'])}, indent=2))
