from pathlib import Path
from collections import Counter
from hashlib import sha256
import json, shutil, subprocess, tempfile

from run import JOB, OUTPUT, ROOT, MANIFEST, PLATFORM, stopped, verify_install

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

package=verify_install()
assert not OUTPUT.exists() and stopped()
archive=ROOT/'dist/installers-1.0.2/Stranded-0.5.2-Localization-macOS.zip'
checksum_file=ROOT/'dist/installers-1.0.2/Stranded-0.5.2-Localization-SHA256.txt'
expected=dict(line.strip().split('  ',1)[::-1] for line in checksum_file.read_text().splitlines())
assert digest(archive)==expected[archive.name]
original_sha=MANIFEST['sourceArchiveSHA256']
assert digest(ROOT/'Stranded-0.5.2-mac.zip')==original_sha
textures=[r for r in read(ROOT/'extracted/manifest.json')['files'] if r['output'].startswith('textures/')]
assert len(textures)==22 and all(digest(ROOT/'extracted'/r['output'])==r['sha256'] for r in textures)
blueprint=read(ROOT/'dist/screenshots/evidence/capture.json')
for row in blueprint['images']:
    assert digest(ROOT/'dist/screenshots/ru'/row['filename'])==row['sha256']
assert not (Path.home()/'Library/RenPy/Stranded2-1603811031').exists()
per_locale={}
all_images=[]
with tempfile.TemporaryDirectory(prefix='.patch-24-',dir=OUTPUT.parent) as tmp:
    batch=Path(tmp)/'patch-24'
    final=batch/'png'
    evidence=batch/'evidence'
    final.mkdir(parents=True)
    evidence.mkdir()
    for lang, runtime in MANIFEST['locales'].items():
        state=JOB/'locales'/lang
        receipt=read(state/'receipt.json')
        assert receipt['runtimeLocale']==runtime and receipt['automatedResult']=='pass'
        assert not list((state/'saves').rglob('*.save'))
        assert receipt['translationSHA256']==digest(ROOT/'localization/game-text'/f'{lang}.jsonl')
        assert [row['order'] for row in receipt['images']]==list(range(1,7))
        assert not (state/'runtime.log').read_bytes().strip()
        for row in receipt['images']:
            png=state/'frames'/row['filename']
            assert png.name.startswith(lang+'-') and digest(png)==row['sha256']
            target=final/png.name
            assert not target.exists()
            shutil.copy2(png,target)
            assert digest(target)==row['sha256']
            all_images.append(row)
        written=evidence/lang
        written.mkdir()
        for name in ('receipt.json','events.jsonl','runtime.log','plan.json'):
            shutil.copy2(state/name,written/name)
        per_locale[lang]=dict(runtimeLocale=runtime,receiptSHA256=digest(written/'receipt.json'),
            gameStopped=True,regularSavesCreated=0,automatedResult='pass', visualReview='pending')
    assert len(all_images)==144 and len(list(final.iterdir()))==144
    assert len({i['sha256'] for i in all_images})==144
    dims=Counter((i['width'],i['height']) for i in all_images)
    for name in ('capture.rpy','run.py','capture-inputs.sha256','batch.log'):
        shutil.copy2(JOB/name,evidence/name)
    if (JOB/'locales/es/ocr.jsonl').is_file():
        shutil.copy2(JOB/'locales/es/ocr.jsonl',evidence/'es/ocr-pilot.jsonl')
    artifacts={str(p.relative_to(evidence)):digest(p) for p in sorted(evidence.rglob('*')) if p.is_file()}
    group=dict(PLATFORM,schemaVersion=1,kind='patched-screenshot-capture',installerVersion='1.0.2',
        result='capture-pass-review-pending', automatedResult='pass',visualReviewStatus='pending',
        sourceArchiveSHA256=original_sha, installerArchiveSHA256=digest(archive),
        overlayRevision=package['revision'],originalArchiveRpaSHA256=package['archiveSHA256'],
        installedFiles=len(package['files']),captureMethod='Exact game-native renderer with an isolated Ren’Py capture bridge; deterministic screen and translation IDs; temporary save directory per locale.',
        dimensionCounts={f'{w}x{h}':n for (w,h),n in dims.items()},
        originalsUnchanged={'sourceTextures':22,'previousRussianScreenshots':6},
        gameStopped=True,disposableRuntimeRemoved=True,
        locales=per_locale,images=all_images,evidenceSHA256=artifacts)
    assert stopped()
    disposable=JOB/'runtime'
    assert disposable.is_dir() and not disposable.is_symlink()
    assert {p.name for p in disposable.iterdir()}=={'Stranded.app'}
    shutil.rmtree(disposable)
    write(evidence/'capture.json',group)
    write(evidence/'native-manifest.json',dict(schemaVersion=1,kind='native-screenshots',
        scope='All six approved Stranded 0.5.2 VN Revival views for each of the 24 patched locales',
        provenance={'capture':{'path':str(OUTPUT/'evidence/capture.json'),
                              'sha256':digest(evidence/'capture.json')}},
        images=all_images))
    batch.rename(OUTPUT)
assert {p.name:digest(p) for p in (OUTPUT/'png').iterdir()}=={i['filename']:i['sha256'] for i in all_images}
print(f'{len(all_images)} original PNGs at {OUTPUT}/png. Sizes: {dict(dims)}.')
print('Aggregate manifest SHA-256:', digest(OUTPUT/'evidence/capture.json'))
