from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json, os, shutil, struct, subprocess, sys, time

from integrate_renpy import INVENTORY, ROOT, context_key, records

JOB = Path(__file__).resolve().parent
APP = JOB / 'runtime/Stranded.app/Contents'
GAME = APP / 'Resources/autorun/game'
EXE = APP / 'MacOS/Stranded'
OUTPUT = ROOT / 'dist/screenshots/patch-24-1.0.2'
MANIFEST = json.loads((ROOT / 'dist/stranded-0.5.2-renpy-text-1.0.2/manifest.json').read_text())
PLATFORM = {"game": "stranded", "version": "0.5.2", "platform": "macOS", "engine": "Ren’Py 8.6.1.26111705"}
RTL = {'ar','fa','he'}
STORY = (
    (3, 'airport', 'checkpoint_story_prologue_airport', 'b8e1c9c8', 'checkpoint_story_prologue_plane_crash'),
    (4, 'airplane', 'checkpoint_story_prologue_plane_crash', '10ebfbc4', 'chapter1'),
    (1, 'waking-up', 'chapter1', '627945f4', None),
    (2, 'first-aid', 'chapter1', '0ce4d92c', None),
)
UI = (
    (5, 'main-menu', 'main_menu', ('literal:game/screens_navigation.rpy:121:28',
                                 'literal:game/screens_navigation.rpy:129:28')),
    (6, 'language-settings', 'preferences/language', ('literal:game/screens_preferences.rpy:50:20',
        'literal:game/screens_preferences.rpy:74:20', 'literal:game/screens_preferences.rpy:443:21')),
)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def output_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    temp.replace(path)


def plan(code):
    source = {r['id']:r for r in records(INVENTORY/'display-text.jsonl')}
    locale_path = ROOT/'localization/game-text'/f'{code}.jsonl'
    text = {r['id']:r['text'] for r in records(locale_path)}
    story = []
    for slot, slug, prefix, tail, jump in STORY:
        identifier = prefix+'_'+tail
        story.append(dict(file=f'{code}-{slot:02}-{slug}.png', id=identifier,
                          prefix=prefix+'_', text=text['say:'+identifier], jump=jump))
    ui = []
    for slot, slug, screen, ids in UI:
        strings = {source[k]['source']+context_key(source[k]):text[k] for k in ids}
        ui.append(dict(file=f'{code}-{slot:02}-{slug}.png',screen=screen,strings=strings))
    return dict(runtimeLocale=MANIFEST['locales'][code], locale=code, story=story, ui=ui,
                translationSHA256=digest(locale_path))


def stopped():
    return subprocess.run(['pgrep','-x','Stranded'],capture_output=True).returncode == 1


def verify_install():
    resources = JOB/'installer/Stranded Translation Installer.app/Contents/Resources'
    package = json.loads((resources/'PackageConfig.json').read_text())
    assert set(package['languageCodes'])==set(MANIFEST['locales'].values())
    assert package['revision']==digest(ROOT/'dist/stranded-0.5.2-renpy-text-1.0.2/manifest.json')
    assert len(package['files'])==585
    for entry in package['files']:
        assert digest(GAME/entry['path'])==entry['sha256'], entry['path']
    assert digest(GAME/'archive.rpa')==package['archiveSHA256']
    return package


def capture(code):
    assert stopped(), 'Another Stranded process is active.'
    state = JOB/'locales'/code
    state.mkdir(parents=True, exist_ok=True)
    for name in ('frames','saves','multipersistent'):
        (state/name).mkdir(exist_ok=True)
    config = plan(code)
    plan_path = state/'plan.json'
    if plan_path.exists():
        assert json.loads(plan_path.read_text()) == config
    else:
        output_json(plan_path,config)
    recorded = {row['file']:row for row in records(state/'events.jsonl') if 'file' in row} if (state/'events.jsonl').exists() else {}
    assert set(recorded) == {p.name for p in (state/'frames').iterdir()}
    story = [spec.copy() for spec in config['story'] if spec['file'] not in recorded]
    for index, spec in enumerate(story):
        if index+1<len(story):
            next_label=story[index+1]['prefix'].rstrip('_')
            spec['jump'] = None if spec['prefix']==story[index+1]['prefix'] else next_label
    attempt = dict(config, story=story, ui={r['screen']:r for r in config['ui'] if r['file'] not in recorded},
                   startLabel=story[0]['prefix'].rstrip('_') if story else None)
    output_json(state/'attempt.json',attempt)
    env=dict(os.environ,STRANDED_CAPTURE_DIR=str(state), RENPY_MULTIPERSISTENT=str(state/'multipersistent'),
        RENPY_NO_STEAM='1',RENPY_SIMPLE_EXCEPTIONS='1',RENPY_SKIP_SPLASHSCREEN='1',
        RENPY_PATH_TO_SAVES=str(state/'saves'))
    with (state/'runtime.log').open('ab') as log:
        proc = subprocess.Popen([str(EXE),'--savedir',str(state/'saves')],cwd=state,env=env,
                                stdout=log,stderr=subprocess.STDOUT)
        (state/'game.pid').write_text(str(proc.pid)+'\n')
        try:
            result = proc.wait(timeout=160)
        except (KeyboardInterrupt,subprocess.TimeoutExpired):
            proc.terminate()
            try: proc.wait(timeout=6)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=5)
            raise
    assert result == 0, (code,result)
    assert stopped(), code
    events = records(state/'events.jsonl')
    destinations = {spec['file']:spec for spec in config['story']+config['ui']}
    results = {item['file']:item for item in events if 'file' in item}
    assert results.keys()==destinations.keys(), (code,results)
    assert all(r['locale']==config['runtimeLocale'] for r in results.values())
    assert all(results[s['file']]['marker']==s['id'] for s in config['story'])
    assert any(r.get('activeLocale')==config['runtimeLocale'] and r.get('version')=='0.5.2' for r in events)
    assert any(r.get('uiOverrides') for r in events), code
    assert not list((state/'saves').rglob('*.save'))
    assert not (Path.home()/'Library/RenPy/Stranded2-1603811031').exists()
    assert not (state/'runtime.log').read_text(errors='replace').strip(), (code,'runtime log is not clean')
    images = []
    for filename in sorted(destinations):
        file = state/'frames'/filename
        header = file.read_bytes()[:24]
        assert header[:8]==b'\x89PNG\r\n\x1a\n'
        width,height=struct.unpack('!II',header[16:24])
        assert width>=1280 and abs(width*9-height*16)<=16, (code,width,height)
        images.append(dict(game='stranded',locale=code,order=int(filename.split('-')[1]),
                           direction='rtl' if code in RTL else 'ltr',filename=filename,
                           width=width,height=height,sha256=digest(file)))
    data = dict(PLATFORM, runtimeLocale=config['runtimeLocale'], locale=code, images=images,
                gameStopped=True, regularSavesCreated=0, automatedResult='pass', visualReview='pending',
                translationSHA256=config['translationSHA256'])
    output_json(state/'receipt.json',data)
    print(f'{code}: 6 exact-locale native PNGs; stopped and verified.', flush=True)


if __name__=='__main__':
    requested=sys.argv[1:]
    assert requested and len(set(requested))==len(requested) and set(requested)<=MANIFEST['locales'].keys()
    verify_install()
    for code in requested:
        if (JOB/'locales'/code/'receipt.json').is_file():
            print(f'{code}: using existing verified capture.',flush=True)
        else:
            capture(code)
