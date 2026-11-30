# Pages Router

A dependency-free static-site router for GitHub Pages. Keep source projects in folders, publish short or preserved URLs, and reuse one workflow across repositories.

## Quick start

1. Enable GitHub Pages in the consuming repository: **Settings → Pages → Source → GitHub Actions**.
2. Copy [`examples/deploy.yml`](examples/deploy.yml) into `.github/workflows/deploy.yml` in that repository. It calls `1112leo/pages-router/.github/workflows/deploy.yml@main`.
3. Push to the default branch. No `gh-pages` branch or CNAME file is required by the workflow. Configure custom domains in Pages settings.

Updates to this repository's main branch apply on the next consumer run, not automatically to already published sites. The reusable workflow checks out its own exact workflow commit for the engine, preventing version drift during one run. For immutable deployments, replace `@main` with a reviewed commit SHA.

## Routing

By default, an event folder's `index.html` remains at `/event/`, and its child pages drop the first directory level. Nesting below that is preserved. All URLs are relative to the Pages mount, e.g. `/20th/` on a project site. Resources are isolated under `/_events/<event>/`; old page URLs are redirects with query and hash preserved. Preserve mode keeps pages and resources together.

| Source | flatten (default) | preserve |
| --- | --- | --- |
| `event/index.html` | `/event/` | `/event/` |
| `event/game/index.html` | `/game/` | `/event/game/` |
| `event/game/admin/index.html` | `/game/admin/` | `/event/game/admin/` |

Root HTML and allowed root assets are copied as site-root files. Asset-only folders retain their paths. Optional event `public/` replaces the event source directory; `_root/` adds site-root files. `404.html` is supported. No root landing page is required; set `auto_index` to generate a page list if wanted.

## Configuration

Configuration is optional. Use `pages.config.json` at the site repository root and `deploy.json` inside an event folder. Unknown and duplicate keys fail the build. `$schema` is accepted for editor completion.

### Repository configuration (`pages.config.json`)

```json
{
  "$schema": "https://raw.githubusercontent.com/1112leo/pages-router/main/schemas/pages.schema.json",
  "mode": "preserve",
  "exclude": ["goldenbell/drafts/**"],
  "rebase_absolute": true,
  "auto_index": false
}
```

| Key | Default | Meaning |
| --- | --- | --- |
| `mode` | `flatten` | `flatten` or `preserve` |
| `flatten` | unset | Boolean compatibility alias; cannot coexist with `mode` |
| `source` | `.` | Existing repository-relative static output folder; non-root requires preserve mode |
| `exclude` | `[]` | Glob patterns against repository-relative POSIX paths (including parents; `*` spans directories) |
| `rebase_absolute` | `true` | Prefix site-root HTML references with the detected Pages base path; set false for already-prefixed sites |
| `auto_index` | `false` | Generate a root page listing if no root index exists |
| `$schema` | unset | Editor schema URI |

### Event configuration (`event/deploy.json`)

```json
{
  "$schema": "https://raw.githubusercontent.com/1112leo/pages-router/main/schemas/event.schema.json",
  "mode": "preserve",
  "mount": "/gb",
  "aliases": ["/old-goldenbell"],
  "exclude": ["drafts/**", "test.html"]
}
```

`mode` inherits the repository setting unless overridden (`flatten` is also accepted as a boolean alias). `mount` and `aliases` require preserve mode and are site-relative path prefixes. The old event prefix automatically redirects when mount is renamed. Aliases redirect each existing HTML page, not arbitrary nonexistent routes or asset files. Exclusions are relative to the event publish folder. Root-relative links in HTML refer to the site, not the event; relative references are recommended when mounting an event at a custom path.

## Local CLI

Run from the repository containing the site, using Python 3 and the absolute path to a clone of this router:

```sh
python3 ~/pages-router/src/router.py build
python3 ~/pages-router/src/router.py validate --base-path /20th
python3 ~/pages-router/src/router.py routes --base-path /20th
python3 ~/pages-router/src/router.py preview --base-path /20th --port 8000
python3 ~/pages-router/src/router.py init
```

`build` writes `_site/` and refuses to overwrite it; remove only generated output before rebuilding. `validate` and `routes` build in a temporary directory; preview binds to localhost and uses a temporary mounted tree. `init` writes a minimal config only if none exists. The Actions job summary lists canonical routes, counts and build time.

## Asset and URL rules

Use relative HTML/CSS/JS URLs. For shared module resources in flattened sites use `new URL('../assets/file.json', import.meta.url)`. HTML attribute URLs and supported inline CSS URLs are rewritten; external CSS and module files keep their relative layout, and arbitrary JavaScript/document-relative dynamic URLs cannot be rewritten reliably. Preserve mode is recommended for apps using complex relative URLs or dynamic document paths. Site-relative HTML absolute URLs are rebased; use full external URLs for cross-repository links. The engine cannot resolve CSS/JS hardcoded absolute URLs, service worker scopes, manifest URLs, SPA history fallback, server routing, or build frameworks automatically. For existing generated output use `source` and preserve mode; the router does not run npm or other build commands.

Default filters exclude known development files and credential-looking names, but they are not a security boundary. Never put secrets in public repositories, even in excluded paths. For new events with development files, use an explicit `public/` directory. Hidden paths (including `.well-known`) are currently excluded. Symlinks are rejected. Duplicate routes, reserved names, case/Unicode conflicts and selected missing flattened HTML references fail before upload. Preserve mode does not verify every link or asset, nor does any mode guarantee runtime behavior. Test browser interactions and authentication after a routing/domain migration.

## Tests and maintenance

```sh
for f in tests/test_*.py; do python3 "$f" || exit; done
```

The test workflow runs regression tests on pushes and pull requests. The consumer workflow only deploys its default branch and allows manual dispatch. It detects the Pages base path before building and checks it again before deploy, and retries a failed deploy once. No schedules are used. Pages settings and Actions access policy remain the responsibility of each consumer repository. GitHub Pages limits still apply.

## Examples

- Student council: default flatten, no config needed.
- Sigma: `{"mode":"preserve"}`.
- A mixed repository: default flatten; put `{"mode":"preserve"}` in the one event that needs it.
- Prebuilt site: `{"mode":"preserve","source":"dist","rebase_absolute":false}` only if generated URLs already target the correct mount.
