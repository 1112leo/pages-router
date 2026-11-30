"""Build a configurable static GitHub Pages site without changing its source tree."""
from pathlib import Path, PurePosixPath as P
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit, unquote, quote
import html
import fnmatch
import argparse
import tempfile
import time
import json
import os
import posixpath
import re
import shutil
import sys
import unicodedata

ROOT = Path.cwd()
SITE = ROOT / '_site'
BASE = os.environ.get('PAGES_BASE_PATH', '').rstrip('/')
if BASE and (not re.fullmatch(r'(?:/[A-Za-z0-9._~-]+)+', BASE)
             or any(p in {'.', '..'} for p in BASE.split('/'))):
    raise ValueError(f'Invalid Pages base path: {BASE!r}')

def mounted(path):
    # path is a URL path relative to the Pages site root.
    return BASE + path
# These are browser-facing formats, NOT a security boundary. Use public/ for
# events containing development data; never store secrets in public repositories.
EXT = set('html htm css js mjs json svg png jpg jpeg gif webp avif ico woff woff2 ttf otf wasm mp3 mp4 webm ogg wav pdf webmanifest txt vtt csv glb gltf bin xml rss atom webp apng opus flac m4a mov webvtt webmanifest wasm tiff tif'.split())
SKIP = set('node_modules tests test docs scripts __pycache__ private backups backup coverage .git .github _site'.split())
RESERVED = {'_events', '_site', 'index.html', '404.html', 'cname', 'pages.config.json', 'deploy.json'}
PAGES = {'.html', '.htm'}
claims = {}
written = {}
REBASE_ABSOLUTE = True
ROUTES = {}
REDIRECTS = {}
GLOBAL_EXCLUDE = []


def fail(message):
    raise ValueError(message)


def key(value):
    return unicodedata.normalize('NFC', str(value)).casefold()


def safe_part(part):
    if (not part or part in {'.', '..'} or any(c in part for c in '\\?#%')
            or any(ord(c) < 32 or ord(c) == 127 for c in part)):
        fail(f'Unsupported URL path component: {part!r}')


def put(path, owner, content=None, source=None):
    # Check case/Unicode and file-versus-directory conflicts, not just exact paths.
    path = P(path)
    for part in path.parts:
        safe_part(part)
    for p in (*reversed(path.parents), path):
        if p == P('.'):
            continue
        k = key(p)
        is_file = p == path
        if k in written:
            old, old_file, old_owner = written[k]
            if old != p or old_file or is_file:
                fail(f'Output collision: {p} ({owner}) vs {old} ({old_owner})')
        else:
            written[k] = (p, is_file, owner)
    dst = SITE / path
    dst.parent.mkdir(parents=True, exist_ok=True)
    if source is not None:
        shutil.copyfile(source, dst)
    else:
        dst.write_text(content, encoding='utf-8')


def claim(path, owner):
    top = key(path.parts[0])
    if top in RESERVED:
        fail(f'Reserved public route: {path}')
    old = claims.setdefault(top, owner)
    if old != owner:
        fail(f'Route collision: /{path.parts[0]} ({old} vs {owner})')


def config(path, allowed, default):
    if path.is_symlink():
        fail(f'Symlink not allowed: {path}')
    if not path.exists():
        return dict(default)
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                fail(f'Duplicate configuration key: {path}: {k}')
            result[k] = v
        return result
    try:
        data = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)
    except (OSError, ValueError) as exc:
        fail(f'Invalid configuration: {path}: {exc}')
    if not isinstance(data, dict) or set(data) - (allowed | {'$schema'}):
        fail(f'Unknown configuration keys or non-object: {path}')
    return {**default, **data}


def mode_of(settings, path, default):
    if 'flatten' in settings:
        if 'mode' in settings or type(settings['flatten']) is not bool:
            fail(f'Use either mode or a boolean flatten in {path}')
        return 'flatten' if settings['flatten'] else 'preserve'
    mode = settings.get('mode', default)
    if mode not in ('flatten', 'preserve'):
        fail(f'Unknown mode in {path}: {mode!r}')
    return mode


def source_folder(value):
    if not isinstance(value, str) or not value or '\\' in value or value.startswith('/'):
        fail('source must be a repository-relative directory')
    p = P(value)
    if any(part == '..' for part in p.parts):
        fail('source cannot escape the repository')
    out = ROOT
    for part in p.parts:
        safe_part(part)
        if part.startswith('.') or part.casefold() in SKIP | RESERVED:
            fail(f'Invalid source directory: {value}')
        out = out / part
        if out.is_symlink():
            fail(f'Symlink not allowed: {out}')
    if not out.is_dir():
        fail(f'Source directory does not exist: {value}')
    return out


def patterns(value, label):
    if not isinstance(value, list) or any(not isinstance(x, str) or not x or x.startswith('/') or '\\' in x or '..' in x.split('/') for x in value):
        fail(f'Invalid exclude patterns: {label}')
    return value


def excluded(path, rules):
    # Match against POSIX paths, including parents. * may span directories.
    return any(fnmatch.fnmatchcase(p.as_posix(), rule) for p in (path, *path.parents) for rule in rules)


def mount_path(value):
    if not isinstance(value, str) or not re.fullmatch(r'/[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)*/?', value):
        fail(f'Invalid mount or alias: {value!r}')
    p = P(value.strip('/'))
    if any(part in {'.', '..'} or part.startswith('.') or key(part) in RESERVED for part in value.strip('/').split('/')):
        fail(f'Reserved mount or alias: {value!r}')
    return p


def scan(folder, shallow=False, explicit=False, exclude=()):
    files = {}
    for here, dirs, names in os.walk(folder, followlinks=False):
        here = Path(here)
        for name in sorted(dirs + names):
            if (here / name).is_symlink():
                fail(f'Symlink not allowed: {here / name}')
        dirs[:] = [] if shallow else sorted(n for n in dirs if not n.startswith('.') and n.casefold() not in SKIP)
        for name in sorted(names):
            n = name.casefold()
            file = here / name
            if not file.is_file() or n.startswith('.') or excluded(P(file.relative_to(ROOT).as_posix()), GLOBAL_EXCLUDE) or excluded(P(file.relative_to(folder).as_posix()), exclude):
                continue
            if n in {'pages.config.json', 'deploy.json'} or n.startswith(('readme', 'deploy-', 'serve.', 'package', 'tsconfig', 'firebase.transition')):
                continue
            if n in {'firebase.json', 'firebase-debug.log', 'id_rsa', 'id_ed25519'} or file.suffix.lower() in {'.pem', '.key', '.p12', '.pfx', '.jks', '.keystore'} or 'firestore.' in n or any(x in n for x in ('service-account', 'serviceaccount', 'credential', 'private-key', 'private_key', 'backup', 'secret')):
                continue
            if re.search(r'\.(?:test|spec)\.[cm]?[jt]sx?$', n) or n in {'build.mjs', 'build.cjs', 'test-harness.cjs'}:
                continue
            # Preserve third-party notices (including extensionless LICENSE files).
            notice = n == 'license' or n == 'notice' or n.startswith(('license.', 'notice.', 'copying'))
            if not explicit and not notice and file.suffix.lower().lstrip('.') not in EXT:
                continue
            rel = P(file.relative_to(folder).as_posix())
            for part in rel.parts:
                safe_part(part)
            if rel.name.casefold() == 'index.html' and rel.name != 'index.html':
                fail(f'Use lowercase index.html: {file}')
            files[rel] = file
    return files


def url(path):
    if path.name == 'index.html':
        return mounted('/' if path.parent == P('.') else '/' + quote(path.parent.as_posix(), safe='/') + '/')
    return mounted('/' + quote(path.as_posix(), safe='/'))


def asset(event, path):
    return mounted('/_events/' + quote(event, safe='') + '/' + quote(path.as_posix(), safe='/'))


def redirect(path, target, owner):
    REDIRECTS[url(path)] = target
    # JSON string is script-safe because target is percent-encoded.
    put(path, owner, '<!doctype html><html lang="ko"><meta charset="utf-8">'
        '<meta name="robots" content="noindex"><title>페이지 이동</title>'
        '<script>location.replace(' + json.dumps(target) + '+location.search+location.hash)</script>'
        '<a href="' + html.escape(target, quote=True) + '">이동</a></html>')


class Rewrite(HTMLParser):
    def __init__(self, event, rel, routes, files):
        super().__init__(convert_charrefs=False)
        self.event, self.rel, self.routes, self.files = event, rel, routes, files
        self.out = []
        self.in_style = False

    def resolve(self, value, navigation=False, resource_only=False):
        raw = value.strip()
        u = urlsplit(raw)
        if u.scheme or u.netloc or raw.startswith('//') or not u.path:
            return value  # external links, hash and query
        if raw.startswith('/'):
            # A single slash is site-relative; use full URLs across sites.
            return urlunsplit(('', '', mounted(u.path) if REBASE_ABSOLUTE else u.path, u.query, u.fragment))
        if self.event is None:
            return value  # root HTML retains its original relative layout
        path = posixpath.normpath(posixpath.join(self.rel.parent.as_posix(), unquote(u.path)))
        if path == '..' or path.startswith('../'):
            if navigation and not resource_only:
                # Event-level ../ is the site root; cross-event links should be /absolute/.
                if path == '..':
                    target = '/'
                else:
                    target = '/' + quote(posixpath.normpath('/' + path).lstrip('/'), safe='/')
                    if u.path.endswith('/') and not target.endswith('/'):
                        target += '/'
                return urlunsplit(('', '', mounted(target), u.query, u.fragment))
            fail(f'Asset escapes event: {self.event}/{self.rel}: {value}')
        p = P(path)
        page = p / 'index.html' if p / 'index.html' in self.routes else p
        if page in self.routes and not resource_only:
            target = url(self.routes[page])
        elif p in self.files and p not in self.routes:
            target = asset(self.event, p)
        else:
            fail(f'Missing local reference: {self.event}/{self.rel}: {value}')
        return urlunsplit(('', '', target, u.query, u.fragment))

    def css(self, value):
        # CSS files are kept in their original event-relative layout. Only inline
        # styles need rebasing. Complex escaped CSS URLs should use an external CSS file.
        def replace(m):
            q = m.group(1) or ''
            v = m.group(2) if q else m.group(3).strip()
            new = self.resolve(v, resource_only=True)
            if new == v:
                return m.group(0)
            return 'url(' + q + new + q + ')'
        value = re.sub(r"url\(\s*(?:(['\"])(.*?)\1|([^'\"()]*))\s*\)", replace, value, flags=re.I | re.S)
        return re.sub(r"(@import\s+)(['\"])(.*?)\2", lambda m: m[1]+m[2]+self.resolve(m[3], resource_only=True)+m[2], value, flags=re.I)

    def srcset(self, value):
        # WHATWG-style tokenization: URL token may contain commas (e.g. data URLs).
        out = []
        i = 0
        while i < len(value):
            while i < len(value) and (value[i].isspace() or value[i] == ','):
                i += 1
            start = i
            while i < len(value) and not value[i].isspace():
                i += 1
            token = value[start:i]
            if not token:
                break
            if token.endswith(','):
                out.append(self.resolve(token.rstrip(','), resource_only=True))
                continue
            start = i
            while i < len(value) and value[i] != ',':
                i += 1
            desc = value[start:i].strip()
            out.append(self.resolve(token, resource_only=True) + (' ' + desc if desc else ''))
        return ', '.join(out)

    def tag(self, tag, attrs, closed=False):
        if self.event is not None and tag == 'base' and any(k == 'href' for k, v in attrs):
            fail(f'Existing base href not supported: {self.event}/{self.rel}')
        if tag == 'style':
            self.in_style = True
        result, changed = [], False
        for k, v in attrs:
            new = v
            if v is not None:
                if k in {'src', 'poster', 'data-src'} or (tag == 'object' and k == 'data'):
                    new = self.resolve(v)
                elif k in {'href', 'xlink:href'}:
                    new = self.resolve(v, tag in {'a', 'area'})
                elif k in {'action', 'formaction'}:
                    new = self.resolve(v, True)
                elif k in {'srcset', 'imagesrcset', 'data-srcset'}:
                    new = self.srcset(v)
                elif k == 'style':
                    new = self.css(v)
            changed |= new != v
            result.append((k, new))
        if not changed:
            self.out.append(self.get_starttag_text())
        else:
            self.out.append('<' + tag + ''.join(' ' + k if v is None else ' ' + k + '="' + html.escape(v, quote=True) + '"' for k, v in result) + (' />' if closed else '>'))

    def handle_starttag(self, tag, attrs): self.tag(tag, attrs)
    def handle_startendtag(self, tag, attrs): self.tag(tag, attrs, True)
    def handle_endtag(self, tag):
        if tag == 'style': self.in_style = False
        self.out.append('</' + tag + '>')
    def handle_data(self, data): self.out.append(self.css(data) if self.in_style else data)
    def handle_comment(self, data): self.out.append('<!--' + data + '-->')
    def handle_decl(self, decl): self.out.append('<!' + decl + '>')
    def handle_entityref(self, name): self.out.append('&' + name + ';')
    def handle_charref(self, name): self.out.append('&#' + name + ';')
    def handle_pi(self, data): self.out.append('<?' + data + '>')
    def unknown_decl(self, data): self.out.append('<![' + data + ']>')


def preserve_file(src, dst, owner):
    if dst.suffix.lower() in PAGES: ROUTES[url(dst)] = owner
    # Keeping the actual file tree means HTML, CSS, ES modules and document-relative
    # requests keep their original relationships. Rebase only HTML site-root URLs.
    if BASE and REBASE_ABSOLUTE and dst.suffix.lower() in PAGES:
        parser = Rewrite(None, dst, {}, {})
        parser.feed(src.read_text(encoding='utf-8'))
        parser.close()
        put(dst, owner, ''.join(parser.out))
    else:
        put(dst, owner, source=src)


def build():
    global REBASE_ABSOLUTE, GLOBAL_EXCLUDE
    if SITE.exists() or SITE.is_symlink():
        fail('_site already exists; remove the generated directory before building')
    settings = config(ROOT / 'pages.config.json', {'mode', 'flatten', 'source', 'rebase_absolute', 'exclude', 'auto_index'}, {})
    default_mode = mode_of(settings, 'pages.config.json', 'flatten')
    GLOBAL_EXCLUDE = patterns(settings.get('exclude', []), 'pages.config.json')
    auto_index = settings.get('auto_index', False)
    if type(auto_index) is not bool: fail('auto_index must be a boolean')
    REBASE_ABSOLUTE = settings.get('rebase_absolute', True)
    if type(REBASE_ABSOLUTE) is not bool:
        fail('rebase_absolute must be a boolean')
    source = source_folder(settings.get('source', '.'))
    if source != ROOT and default_mode != 'preserve':
        fail('A custom source requires mode: preserve')
    SITE.mkdir()
    if source != ROOT:
        # Explicit, already built static output. Do not reinterpret its directories
        # as events or generate legacy redirects. Keep its relative layout intact.
        for p, f in scan(source, explicit=True).items():
            if key(p.parts[0]) in {'cname', '_site'}:
                continue
            preserve_file(f, p, 'static source')
    else:
        # Root HTML/assets are ordinary website files. _root remains supported for
        # existing templates. Conflicting paths fail rather than overwriting.
        for p, f in scan(ROOT, shallow=True).items():
            if key(p.parts[0]) in {'cname', '_events', '_site'}:
                fail(f'Reserved root file: {p}')
            if key(p.parts[0]) not in RESERVED:
                claim(p, 'root')
            preserve_file(f, p, 'root')
        if (ROOT / '_root').is_symlink(): fail('Symlink not allowed: _root')
        for p, f in scan(ROOT / '_root').items():
            claim(p, 'root')
            preserve_file(f, p, 'root')
        events = []
        for event in sorted(ROOT.iterdir()):
            if event.name.startswith('.') or event.name.casefold() in SKIP | RESERVED | {'_root'}:
                continue
            if event.is_symlink(): fail(f'Symlink not allowed: {event}')
            if not event.is_dir(): continue
            safe_part(event.name)
            event_settings = config(event / 'deploy.json', {'mode', 'flatten', 'mount', 'aliases', 'exclude'}, {})
            mode = mode_of(event_settings, event / 'deploy.json', default_mode)
            public = event / 'public'
            if public.is_symlink(): fail(f'Symlink not allowed: {public}')
            folder = public if public.is_dir() else event
            files = scan(folder, explicit=public.is_dir(), exclude=patterns(event_settings.get('exclude', []), event.name))
            mount = mount_path(event_settings['mount']) if 'mount' in event_settings else P(event.name)
            aliases = event_settings.get('aliases', [])
            if not isinstance(aliases, list): fail(f'aliases must be an array: {event.name}')
            aliases = [mount_path(a) for a in aliases]
            if (mount != P(event.name) or aliases) and mode != 'preserve':
                fail(f'mount and aliases require preserve mode: {event.name}')
            if len(set(map(key, aliases))) != len(aliases) or any(key(a) == key(mount) for a in aliases):
                fail(f'Duplicate alias or alias equals mount: {event.name}')
            if not files: continue
            pages = [p for p in files if p.suffix.lower() in PAGES]
            # Asset-only folders (e.g. shared images) also keep their paths.
            claim(P(event.name), event.name)
            if mode == 'preserve' or not pages:
                claim(mount, event.name)
                for p, f in files.items():
                    preserve_file(f, mount / p, event.name)
                if mount != P(event.name) and P(event.name) not in aliases:
                    aliases.append(P(event.name))
                for alias in aliases:
                    claim(alias, event.name)
                    for p in pages:
                        redirect(alias / p, url(mount / p), event.name)
                print(f'{event.name}: preserve ({len(pages)} page(s))')
                continue
            routes = {}
            for p in pages:
                dst = P(event.name) / p if p == P('index.html') else p
                claim(dst, event.name)
                routes[p] = dst
            events.append((event.name, files, routes))
        for event, files, routes in events:
            local_roots = {d.parts[0] for d in routes.values() if len(d.parts) > 1 and d.parts[0] != event}
            for p, src in files.items():
                if p not in routes:
                    put(P('_events', event) / p, event, source=src)
                    if len(p.parts) > 1 and p.parts[0] in local_roots:
                        claim(p, event)
                        put(p, event, source=src)
                    put(P(event) / p, event, source=src)
            for p, dst in routes.items():
                parser = Rewrite(event, p, routes, files)
                parser.feed(files[p].read_text(encoding='utf-8'))
                parser.close()
                put(dst, event, ''.join(parser.out))
                ROUTES[url(dst)] = event
                old = P(event) / p
                if old != dst: redirect(old, url(dst), event)
                redirect(P('_events', event) / p, url(dst), event)
            print(f'{event}: flatten -> ' + ', '.join(url(p) for p in routes.values()))
    if not any(is_file and path.suffix.lower() in PAGES for path, is_file, _ in written.values()):
        fail('No HTML pages were found; refusing to deploy an empty site')
    if auto_index and not (SITE / 'index.html').is_file():
        links = ''.join(f'<li><a href="{html.escape(r, quote=True)}">{html.escape(r)}</a></li>' for r in sorted(ROUTES))
        put(P('index.html'), 'generated', '<!doctype html><html lang="en"><meta charset="utf-8"><title>Pages</title><h1>Pages</h1><ul>' + links + '</ul></html>')
        ROUTES[url(P('index.html'))] = 'generated'
    if not (SITE / 'index.html').is_file():
        print('::warning::No root index.html; individual page URLs remain available.')
    print(f'Pages mount: {BASE or chr(47)}; default mode: {default_mode}')
    print(f'Built {sum(x[1] for x in written.values())} files')


def summary(elapsed):
    dest = os.environ.get('GITHUB_STEP_SUMMARY')
    if not dest: return
    lines = ['## Pages Router — build', '', f'- Base path: `{BASE or "/"}`', f'- Canonical pages: {len(ROUTES)}', f'- Redirects: {len(REDIRECTS)}', f'- Files: {sum(x[1] for x in written.values())}', f'- Build: {elapsed:.2f}s', '', '| URL | Source |', '| --- | --- |']
    # Keep GitHub summary bounded. Percent-encoded URLs and escaped labels are plain text.
    for route, owner in sorted(ROUTES.items())[:1000]:
        lines.append('| `' + route + '` | ' + html.escape(owner).replace('|', '&#124;').replace('`', '&#96;') + ' |')
    if len(ROUTES) > 1000: lines.append('More routes omitted from summary.')
    with open(dest, 'a', encoding='utf-8') as f: f.write('\n'.join(lines) + '\n')


def main():
    global SITE, BASE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', nargs='?', default='build', choices=['build','validate','routes','preview','init'])
    parser.add_argument('--base-path', default=BASE)
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    BASE = args.base_path.rstrip('/')
    if BASE and (not re.fullmatch(r'(?:/[A-Za-z0-9._~-]+)+', BASE) or any(p in {'.','..'} for p in BASE.split('/'))):
        fail(f'Invalid Pages base path: {BASE!r}')
    if args.command == 'init':
        p = ROOT / 'pages.config.json'
        with p.open('x', encoding='utf-8') as f: f.write(json.dumps({'mode':'flatten'}, indent=2) + '\n')
        print(f'Created {p}')
        return
    start = time.monotonic()
    if args.command == 'build':
        build()
        summary(time.monotonic() - start)
        return
    with tempfile.TemporaryDirectory(prefix='pages-router-') as tmp:
        SITE = Path(tmp) / (BASE.strip('/') if BASE else '_site')
        SITE.parent.mkdir(parents=True, exist_ok=True)
        build()
        if args.command == 'routes':
            for route, owner in sorted(ROUTES.items()): print(f'{route}\t{owner}')
        elif args.command == 'preview':
            from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
            from functools import partial
            directory = tmp if BASE else str(SITE)
            with ThreadingHTTPServer(('127.0.0.1', args.port), partial(SimpleHTTPRequestHandler, directory=directory)) as server:
                print(f'Preview: http://127.0.0.1:{server.server_port}{BASE}/', flush=True)
                try: server.serve_forever()
                except KeyboardInterrupt: pass


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'Build failed: {exc}', file=sys.stderr)
        sys.exit(1)
