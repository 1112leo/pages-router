import json, os, subprocess, sys, tempfile
from pathlib import Path
BUILD = Path(__file__).resolve().parents[1] / 'src' / 'router.py'

def run(files, checks=None, error=None, command='build', base='/sigma'):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for path, text in files.items():
            p = root / path; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding='utf-8')
        result = subprocess.run([sys.executable, str(BUILD), command, '--base-path', base], cwd=root, capture_output=True, text=True, env={**os.environ, 'GITHUB_STEP_SUMMARY':str(root.parent / ('summary-' + root.name))}, timeout=10)
        if error:
            assert result.returncode and error in result.stderr, (result.stdout,result.stderr)
        else:
            assert result.returncode == 0, result.stderr
            if checks: checks(root,result)
        print('PASS', error or command)

sample = {'pages.config.json':json.dumps({'mode':'preserve','exclude':['gb/hidden/**'],'auto_index':True,'$schema':'https://example.org/schema.json'}),'gb/deploy.json':json.dumps({'mount':'/gold','aliases':['/old','/legacy/gb'],'exclude':['drafts/**']}),'gb/index.html':'<a href="run/">Run</a>','gb/run/index.html':'<link href="../style.css">','gb/style.css':'body{}','gb/hidden/x.json':'{}','gb/drafts/index.html':'draft'}
def check(root,r):
    s=root/'_site'
    assert (s/'gold/run/index.html').is_file()
    assert 'href="../style.css"' in (s/'gold/run/index.html').read_text()
    for p in ['old/run/index.html','gb/run/index.html','legacy/gb/run/index.html']:
        assert 'location.replace("/sigma/gold/run/"' in (s/p).read_text()
    assert not (s/'gold/hidden').exists() and not (s/'gold/drafts').exists()
    assert '/sigma/gold/run/' in (s/'index.html').read_text()
run(sample,check)
run(sample,lambda root,r: (not (root/'_site').exists() and '/sigma/gold/run/' in r.stdout) or (_ for _ in ()).throw(AssertionError()),command='routes')
run(sample,lambda root,r: not (root/'_site').exists() or (_ for _ in ()).throw(AssertionError()),command='validate')
run({'a/index.html':'a','a/deploy.json':'{"mode":"preserve","mount":"/../x"}'},error='Reserved mount')
run({'a/index.html':'a','a/deploy.json':'{"mount":"/x"}'},error='require preserve')
run({'a/index.html':'a','a/deploy.json':'{"mode":"preserve","mount":"/b"}','b/index.html':'b'},error='Route collision')
run({'a/index.html':'a','a/deploy.json':'{"mode":"preserve","aliases":["/a"]}'},error='alias equals mount')
run({'a/index.html':'a','a/deploy.json':'{"exclude":["../x"]}'},error='Invalid exclude')
run({'index.html':'x','pages.config.json':'{"auto_index":1}'},error='must be a boolean')
run({},lambda root,r: json.loads((root/'pages.config.json').read_text())['mode']=='flatten' or (_ for _ in ()).throw(AssertionError()),command='init')
run({'pages.config.json':'{}'},error='File exists',command='init')
