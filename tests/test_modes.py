from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess, sys, os, json
from urllib.parse import urljoin
BUILD=Path(__file__).resolve().parents[1] / 'src' / 'router.py'

def run(name, files, check=None, base='', error=None, symlink=None):
    with TemporaryDirectory() as d:
        root=Path(d)
        for path,data in files.items():
            p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data, encoding='utf-8')
        if symlink:
            (root/symlink).symlink_to('/tmp',target_is_directory=True)
        res=subprocess.run([sys.executable,str(BUILD)],cwd=root,env={**os.environ,'PAGES_BASE_PATH':base},capture_output=True,text=True)
        if error:
            assert res.returncode!=0 and error in res.stderr,(name,res.stdout,res.stderr)
        else:
            assert res.returncode==0,(name,res.stdout,res.stderr)
            check(root/'_site',res.stdout)
        print('PASS',name)

def check_preserve(s,stdout):
    read=lambda p:(s/p).read_text()
    assert (s/'goldenbell/run/index.html').exists() and not (s/'run').exists()
    assert not (s/'_events').exists()
    assert 'href="../goldenbell.css"' in read('goldenbell/run/index.html')
    assert read('goldenbell/run/app.js')=="fetch('../questions/data.json'); import './math.js';"
    for p in ('goldenbell/questions/data.json','goldenbell/run/math.js','goldenbell/run/vendor/katex/fonts/font.woff2','goldenbell/run/vendor/katex/LICENSE','assets/logo.svg','style.css','404.html','binary/experience.html','robots.txt','sitemap.xml'):
        assert (s/p).is_file(),p
    assert not any(p.name in {'pages.config.json','deploy.json','build.mjs','app.test.js','app.spec.mjs','package.json','secret.json','private.key','CNAME'} for p in s.rglob('*'))

files={'pages.config.json':'{"mode":"preserve"}','index.html':'<link href="style.css"><a href="goldenbell/run/">start</a>', '404.html':'<a href="/">home</a>', 'style.css':'body{}','assets/logo.svg':'<svg/>','robots.txt':'User-agent: *','sitemap.xml':'<urlset/>','goldenbell/index.html':'<a href="run/">run</a>','goldenbell/goldenbell.css':'body{}','goldenbell/run/index.html':'<link href="../goldenbell.css"><script type="module" src="app.js"></script><a href="/binary/">binary</a>','goldenbell/run/app.js':"fetch('../questions/data.json'); import './math.js';",'goldenbell/run/math.js':'export {};','goldenbell/questions/data.json':'{}','goldenbell/run/vendor/katex/fonts/font.woff2':'x','goldenbell/run/vendor/katex/LICENSE':'MIT','goldenbell/run/app.test.js':'no','goldenbell/run/app.spec.mjs':'no','goldenbell/run/build.mjs':'no','goldenbell/run/package.json':'no','goldenbell/secret.json':'no','goldenbell/private.key':'no','binary/experience.html':'page','CNAME':'example.org'}
run('sigma preserve root',files,check_preserve)
def check_mount(s,stdout):
    check_preserve(s,stdout)
    assert 'href="/sigma/binary/"' in (s/'goldenbell/run/index.html').read_text()
    assert 'href="/sigma/"' in (s/'404.html').read_text()
    assert urljoin('https://example.org/sigma/goldenbell/run/','../questions/data.json')=='https://example.org/sigma/goldenbell/questions/data.json'
run('sigma preserve project mount',files,check_mount,base='/sigma')

def check_mix(s,stdout):
    assert (s/'typing/admin/index.html').is_file()
    assert (s/'goldenbell/run/index.html').is_file() and not (s/'run').exists()
    assert 'location.replace("/20th/typing/"' in (s/'typing-writing/typing/index.html').read_text()
    assert not (s/'_events/goldenbell').exists()
    assert 'href="../style.css"' in (s/'goldenbell/run/index.html').read_text()
    assert (s/'goldenbell/style.css').is_file() and not (s/'goldenbell/deploy.json').exists()
common={'index.html':'root','typing-writing/typing/index.html':'typing','typing-writing/typing/admin/index.html':'admin','goldenbell/run/index.html':'<link href="../style.css">','goldenbell/style.css':'body{}'}
run('default flatten + event preserve', {**common,'goldenbell/deploy.json':'{"flatten":false}'},check_mix,base='/20th')
run('default preserve + event flatten', {**common,'pages.config.json':'{"mode":"preserve"}','typing-writing/deploy.json':'{"mode":"flatten"}'},check_mix,base='/20th')

def check_public(s,stdout):
    assert (s/'festival/game/index.html').exists()
    assert (s/'festival/shared/font.custom').exists()
    assert not (s/'festival/public').exists() and not (s/'festival/source.js').exists()
    assert 'href="../shared/font.custom"' in (s/'festival/game/index.html').read_text()
run('event public directory',{'festival/deploy.json':'{"mode":"preserve"}','festival/public/game/index.html':'<link href="../shared/font.custom">','festival/public/shared/font.custom':'x','festival/source.js':'no'},check_public)

def check_source(s,stdout):
    assert (s/'assets/chunk.abc.js').is_file() and (s/'assets/data.custom').is_file()
    assert (s/'goldenbell/run/index.html').is_file()
    assert not (s/'dist').exists() and not (s/'src').exists() and not (s/'_events').exists()
    assert 'src="/app/assets/chunk.abc.js"' in (s/'index.html').read_text()
    assert not (s/'assets/private.pem').exists()
run('prebuilt source, already rebased',{'pages.config.json':'{"mode":"preserve","source":"dist","rebase_absolute":false}','dist/index.html':'<script src="/app/assets/chunk.abc.js"></script>','dist/assets/chunk.abc.js':'export {};','dist/assets/data.custom':'x','dist/assets/private.pem':'private','dist/goldenbell/run/index.html':'run','src/index.html':'not public'},check_source,base='/app')
run('no root landing page',{'pages.config.json':'{"mode":"preserve"}','app/index.html':'app'},lambda s,o: (assert_no_root(s,o))) if False else None

def assert_no_root(s,o):
    assert not (s/'index.html').exists() and (s/'app/index.html').exists() and 'No root index.html' in o
run('no root landing page',{'pages.config.json':'{"mode":"preserve"}','app/index.html':'app'},assert_no_root)
run('root only',{'index.html':'root','style.css':'body{}'},lambda s,o: (s/'style.css').read_text()=='body{}' or (_ for _ in ()).throw(AssertionError()))
run('invalid mode',{'pages.config.json':'{"mode":"unknown"}','index.html':'root'},error='Unknown mode')
run('unknown setting',{'pages.config.json':'{"mdoe":"preserve"}','index.html':'root'},error='Unknown configuration keys')
run('duplicate setting',{'pages.config.json':'{"mode":"preserve","mode":"flatten"}'},error='Duplicate configuration key')
run('bad event setting',{'index.html':'root','app/deploy.json':'{"flatten":"false"}','app/index.html':'app'},error='boolean flatten')
run('ambiguous event setting',{'index.html':'root','app/deploy.json':'{"flatten":false,"mode":"preserve"}','app/index.html':'app'},error='either mode')
run('source escape',{'pages.config.json':'{"mode":"preserve","source":"../outside"}'},error='cannot escape')
run('missing source',{'pages.config.json':'{"mode":"preserve","source":"dist"}'},error='does not exist')
run('flatten custom source rejected',{'pages.config.json':'{"source":"dist"}','dist/index.html':'site'},error='custom source requires')
run('empty site rejected',{'style.css':'body{}'},error='No HTML pages')
run('preserve and flattened collision',{'index.html':'root','a/deploy.json':'{"mode":"preserve"}','a/index.html':'a','b/a/index.html':'b'},error='Route collision')
run('root and event collision',{'index.html':'root','tool.html':'root tool','a/tool.html':'event tool'},error='Route collision')
run('casefold conflict in preserve',{'pages.config.json':'{"mode":"preserve"}','a/Run/index.html':'a','a/run/index.html':'b'},error='Output collision')
run('symlink rejected',{'index.html':'root'},error='Symlink not allowed',symlink='linked')
