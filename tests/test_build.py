from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess, sys
from urllib.parse import urlsplit
BUILD = Path(__file__).resolve().parents[1] / 'src' / 'router.py'

def run(files, check=None, error=None):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel, data in {'index.html': '<h1>Student Council</h1>', **files}.items():
            f = root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(data, encoding='utf-8')
        result = subprocess.run([sys.executable, str(BUILD)], cwd=root, capture_output=True, text=True)
        if error:
            assert result.returncode != 0 and error in result.stderr, result
        else:
            assert result.returncode == 0, result.stderr
            check(root / '_site')
        print('PASS', error or check.__name__)

def check_site(site):
    read = lambda p: (site / p).read_text()
    p=read('typing/index.html')
    for expected in ['/_events/typing-writing/style.css?v=1', '/_events/typing-writing/typing/app.js', '/write/', '/typing/admin/', '/typing-writing/', 'url(/_events/typing-writing/assets/icon.svg)', '#anchor', 'data:image/png;base64,AAAA 1x', '/_events/typing-writing/assets/icon.svg 2x']:
        assert expected in p, (expected,p)
    assert 'location.replace("/typing/"+location.search+location.hash)' in read('typing-writing/typing/index.html')
    assert 'location.replace("/typing/admin/"' in read('_events/typing-writing/typing/admin/index.html')
    assert 'href="/write/"' in read('typing-writing/index.html')
    assert 'href="/"' in read('typing-writing/index.html')
    assert read('_events/typing-writing/typing/app.js') == "import '../common.js'; fetch(new URL('../db/firebase-config.json',import.meta.url)); fetch('./data.json')"
    assert read('typing/data.json') == '{}'
    assert read('_events/typing-writing/db/firebase-config.json') == '{}'
    assert read('_events/festivalA/style.css') == 'a{}'
    assert read('_events/typing-writing/style.css') != read('_events/festivalA/style.css')
    assert '/_events/festivalA/style.css' in read('game/index.html')
    assert '/game/result/' in read('game/index.html')
    assert (site/'game/result/index.html').exists()
    assert (site/'vote/index.html').exists()
    assert (site/'_events/festivalB/vote/app.mjs').exists()
    assert (site/'favicon.ico').exists()
    assert not any(p.name in {'firestore.rules','private.json','package.json','debug.json','service-account.json'} for p in site.rglob('*'))
    assert (site/'index.html').read_text() == '<h1>Student Council</h1>'

run({
 'typing-writing/index.html':'<a href="../">root</a><a href="./write/">write</a>',
 'typing-writing/typing/index.html': '''<!doctype html><link href="../style.css?v=1"><script type="module" src="./app.js"></script><a href="../write/">write</a><a href="admin/">admin</a><a href="../">hub</a><a href="#anchor">hash</a><style>.x{background:url(../assets/icon.svg)}</style><img srcset="data:image/png;base64,AAAA 1x, ../assets/icon.svg 2x">''',
 'typing-writing/typing/admin/index.html':'<a href="../../write/">write</a>',
 'typing-writing/write/index.html':'write',
 'typing-writing/typing/app.js':"import '../common.js'; fetch(new URL('../db/firebase-config.json',import.meta.url)); fetch('./data.json')",
 'typing-writing/typing/data.json':'{}', 'typing-writing/common.js':'export {};', 'typing-writing/style.css':'body{}',
 'typing-writing/assets/icon.svg':'<svg/>','typing-writing/db/firebase-config.json':'{}','typing-writing/db/firestore.rules':'no','typing-writing/db/scripts/debug.json':'no','typing-writing/private/private.json':'no','typing-writing/db/service-account.json':'no','typing-writing/package.json':'no',
 'festivalA/game/index.html':'<link href="../style.css"><a href="result/">result</a>', 'festivalA/game/result/index.html':'result','festivalA/style.css':'a{}',
 'festivalB/public/vote/index.html':'<script type="module" src="app.mjs"></script>', 'festivalB/public/vote/app.mjs':'export {};','festivalB/private.json':'no','_root/favicon.ico':'ico',
},check_site)
run({'a/game/index.html':'a','b/game/index.html':'b'}, error='Route collision')
run({'a/Game/index.html':'a','b/game/index.html':'b'}, error='Route collision')
run({'a/game/index.html':'<script src="missing.js"></script>'}, error='Missing local reference')
run({'a/game/index.html':'<img src="../../private.png">'}, error='Asset escapes event')
run({'a/game/index.html':'<base href="/">'}, error='Existing base href')
run({'a/_events/index.html':'a'}, error='Reserved public route')
run({'a/Index.html':'a'}, error='Use lowercase index.html')
run({'a/game/index.html':'a','a/Game/index.html':'b'}, error='Output collision')
run({'a/game/index.html':'a','game/index.html':'b'}, error='Route collision')
