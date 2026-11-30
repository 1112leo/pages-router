import os, subprocess, sys, tempfile
from pathlib import Path
from urllib.parse import urljoin
BUILD=Path(__file__).resolve().parents[1] / 'src' / 'router.py'
files={
'index.html':'<link href="/favicon.ico"><a href="/typing/">start</a><a href="https://sc.oshs.kr/21st/">other</a><a href="./calendar/">relative</a>',
'404.html':'<a href="/">home</a>',
'_root/favicon.ico':'test',
'_root/info/index.html':'<a href="/">home</a>',
'event/index.html':'<a href="../">home</a><a href="typing/">typing</a>',
'event/typing/index.html':'''<link href="../style.css?v=1"><script type="module" src="app.js"></script><a href="../write/?x=1#z">write</a><a href="../../">home</a><a href="/typing/admin/">admin</a><a href="//example.org/a">external</a><img src="../assets/icon.svg"><style>.a{background:url(/favicon.ico)}.b{background:url(../assets/icon.svg)}</style>''',
'event/typing/admin/index.html':'<a href="../../write/">write</a>',
'event/typing/app.js':"import '../common.js'; fetch(new URL('../assets/data.json',import.meta.url)); fetch('./data.json')",
'event/typing/data.json':'{}','event/style.css':'a{background:url(assets/icon.svg)}','event/assets/icon.svg':'<svg/>','event/assets/data.json':'{}','event/common.js':'export {};', 'event/write/index.html':'<a href="../typing/">typing</a>',
'festivalB/public/vote/index.html':'<a href="/typing/">typing</a><img src="../img.png">','festivalB/public/img.png':'image'
}
for base in ('','/','/20th','/21st','/my-project/'):
 with tempfile.TemporaryDirectory() as d:
  root=Path(d)
  for path,content in files.items():
   p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content)
  b=base.rstrip('/')
  res=subprocess.run([sys.executable,str(BUILD)],cwd=root,env={**os.environ,'PAGES_BASE_PATH':base},text=True,capture_output=True)
  assert res.returncode==0,res.stderr
  site=root/'_site';read=lambda p:(site/p).read_text();html=read('typing/index.html')
  for expect in ('/_events/event/style.css?v=1','/_events/event/typing/app.js','/write/?x=1#z','/typing/admin/','/_events/event/assets/icon.svg','/favicon.ico'):
   assert b+expect in html,(base,expect,html)
  assert f'href="{b}/"' in html
  assert 'href="//example.org/a"' in html
  assert f'location.replace("{b}/typing/"+location.search+location.hash)' in read('event/typing/index.html')
  assert f'location.replace("{b}/typing/admin/"' in read('_events/event/typing/admin/index.html')
  assert f'href="{b}/favicon.ico"' in read('index.html')
  assert f'href="{b}/"' in read('404.html') and f'href="{b}/"' in read('info/index.html')
  assert 'https://sc.oshs.kr/21st/' in read('index.html') and './calendar/' in read('index.html')
  assert f'href="{b}/typing/"' in read('vote/index.html')
  assert f'{b}/_events/festivalB/img.png' in read('vote/index.html')
  origin='https://sc.oshs.kr'; module=origin+b+'/_events/event/typing/app.js'
  for ref in ('../common.js','../assets/data.json'):
   resolved=urljoin(module,ref);assert (site/resolved.removeprefix(origin+b+'/')).is_file()
  assert (site/'typing/data.json').is_file()
  assert not (site/b.strip('/')).exists() if b else True
  print('PASS mount',base or '(empty)')
for bad in ('https://example.org/20th','/../bad','/20th?x=1','//foo'):
 with tempfile.TemporaryDirectory() as d:
  res=subprocess.run([sys.executable,str(BUILD)],cwd=d,env={**os.environ,'PAGES_BASE_PATH':bad},capture_output=True,text=True)
  assert res.returncode!=0 and 'Invalid Pages base path' in res.stderr,res.stderr
  print('PASS invalid mount',bad)
