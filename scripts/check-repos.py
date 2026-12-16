#!/usr/bin/env python3
"""Checks every company repo against the standard (STANDARD.md). Read-only: it changes nothing.

    python .github/scripts/check-repos.py            # all repos in repos.conf
    python .github/scripts/check-repos.py czero-lpr  # one repo

Needs git with access to the organisation's repos. Keeps light copies in ~/.cache/czero-repos.
Exit code 1 if anything FAILs, so it can also run in CI.
"""
import os, re, subprocess, sys, json, urllib.request

ORG = 'C-Zero-Sdn-Bhd'
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.path.expanduser('~'), '.cache', 'czero-repos')
STD_WORKFLOWS = ['ci.yml', 'deploy-staging.yml', 'release.yml', 'monthly-report.yml']
RUNBOOK_DEPLOYED = ['## Where it runs', '## Settings (names only, never values)', '## Deploy and roll back',
                    '## Logs and status', '## Database', '## Common problems']
RUNBOOK_NONE = ['## Where it runs', '## Settings (names only, never values)', '## Deploy and roll back']
MUST_HAVE = ['README.md', 'docs/runbook.md', '.gitattributes', '.editorconfig', '.github/dependabot.yml', '.github/CODEOWNERS']
SKIP_ORG = {'.github', '.github-private', 'repo-template'}

fails = warns = passes = 0
def ok(r, m):
    global passes; passes += 1
def bad(r, m):
    global fails; fails += 1; print(f'FAIL {r}: {m}')
def note(r, m):
    global warns; warns += 1; print(f'WARN {r}: {m}')

def git(repo, *a, check=False):
    p = subprocess.run(['git', '-C', os.path.join(CACHE, repo), *a], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if check and p.returncode: raise RuntimeError(p.stderr.strip())
    return p.stdout if p.returncode == 0 else None

def sync(repo):
    d = os.path.join(CACHE, repo)
    if not os.path.isdir(d):
        os.makedirs(CACHE, exist_ok=True)
        p = subprocess.run(['git', 'clone', '-q', '--bare', '--filter=blob:none', f'https://github.com/{ORG}/{repo}.git', d], capture_output=True, text=True)
        if p.returncode: return p.stderr.strip()
    p = subprocess.run(['git', '-C', d, 'fetch', '-q', '--prune', '--tags', 'origin', '+refs/heads/*:refs/heads/*'], capture_output=True, text=True)
    return p.stderr.strip() if p.returncode else None

def show(repo, ref, path): return git(repo, 'show', f'{ref}:{path}')
def files(repo, ref, path=''):
    out = git(repo, 'ls-tree', '--name-only', f'{ref}:{path}' if path else ref)
    return out.split() if out else []

def compose_built(text):
    """{service: image} for services that have build: (simple indentation reader, no YAML library needed)."""
    out, svc, build, image, in_services = {}, None, False, None, False
    def flush():
        if svc and build: out[svc] = image
    for line in text.splitlines():
        if re.match(r'^services:\s*$', line): in_services = True; continue
        if re.match(r'^\S', line): flush(); svc = None; in_services = line.startswith('services:'); continue
        m = re.match(r'^  ([A-Za-z0-9_.-]+):\s*$', line)
        if in_services and m: flush(); svc, build, image = m.group(1), False, None; continue
        if svc and re.match(r'^    build:', line): build = True
        m = re.match(r'^    image:\s*(\S+)', line)
        if svc and m: image = m.group(1).strip('"\'')
    flush(); return out

def env_file(text):
    d = {}
    for line in text.splitlines():
        m = re.match(r'^([A-Z_][A-Z0-9_]*)=(.*)$', line.strip())
        if m: d[m.group(1)] = m.group(2).strip('"')
    return d

def check(repo, deploys, extras):
    err = sync(repo)
    if err: bad(repo, f'cannot fetch ({err})'); return
    branches = (git(repo, 'branch', '--format=%(refname:short)') or '').split()
    for b in ('main', 'staging'):
        (ok if b in branches else bad)(repo, f'branch {b}')
    if not {'main', 'staging'} <= set(branches): return
    others = [b for b in branches if b not in ('main', 'staging') and not b.startswith('dependabot/')]
    if others: note(repo, f'other branches still on GitHub: {", ".join(others)} (delete them once merged)')
    if subprocess.run(['git', '-C', os.path.join(CACHE, repo), 'merge-base', '--is-ancestor', 'main', 'staging']).returncode:
        bad(repo, 'main has changes that staging does not (merge main into staging)')
    for ref in ('main', 'staging'):
        for f in MUST_HAVE:
            (ok if show(repo, ref, f) is not None else bad)(repo, f'{ref}: has {f}')
        rd = show(repo, ref, 'README.md') or ''
        if '<!-- at-a-glance' not in rd: bad(repo, f'{ref}: README has no at-a-glance block')
        rb = show(repo, ref, 'docs/runbook.md') or ''
        want = RUNBOOK_NONE if deploys == ['none'] else RUNBOOK_DEPLOYED
        pos = [rb.find(h) for h in want]
        if not rb.startswith('# Runbook: ') or -1 in pos or pos != sorted(pos):
            bad(repo, f'{ref}: docs/runbook.md is not in the standard layout (needs, in order: {", ".join(h[3:] for h in want)})')
        wf = files(repo, ref, '.github/workflows')
        for w in STD_WORKFLOWS:
            if w not in wf: bad(repo, f'{ref}: missing .github/workflows/{w}')
            elif show(repo, ref, f'.github/workflows/{w}') != show('repo-template', 'main', f'.github/workflows/{w}'):
                bad(repo, f'{ref}: .github/workflows/{w} differs from repo-template (copy it again; never edit the copies)')
        for w in wf:
            if w not in STD_WORKFLOWS and w.replace('.yml', '').replace('.yaml', '') not in extras:
                bad(repo, f'{ref}: extra workflow {w} (remove it, or list it in repos.conf if it is really needed)')
        tracked = (git(repo, 'ls-tree', '-r', '--name-only', ref) or '').split('\n')
        envs = [t for t in tracked if re.search(r'(^|/)\.env(\.|$)', t) and not t.endswith('.example') and not t.startswith('deploy/')]
        if envs: bad(repo, f'{ref}: settings files in git: {", ".join(envs[:5])} (remove them; values belong on the server)')
        dep = [f[:-4] for f in files(repo, ref, 'deploy') if f.endswith('.env')]
        want_dep = [] if deploys == ['none'] else deploys
        if sorted(dep) != sorted(want_dep):
            bad(repo, f'{ref}: deploy/ has {dep or "nothing"}, repos.conf says {want_dep or "none"}')
        for e in dep:
            v = env_file(show(repo, ref, f'deploy/{e}.env') or '')
            miss = [k for k in ('SERVER', 'DEPLOY_PATH', 'COMPOSE_FILE') if not v.get(k)]
            if miss: bad(repo, f'{ref}: deploy/{e}.env lacks {", ".join(miss)}'); continue
            comp = show(repo, ref, v['COMPOSE_FILE'])
            if comp is None: bad(repo, f'{ref}: deploy/{e}.env names {v["COMPOSE_FILE"]}, which is not in the repo'); continue
            built = compose_built(comp)
            if not built: bad(repo, f'{ref}: {v["COMPOSE_FILE"]} builds nothing (services need build:)')
            for s, img in built.items():
                exp = f'ghcr.io/c-zero-sdn-bhd/{repo}-{s}:{e}'
                if img != exp: bad(repo, f'{ref}: {v["COMPOSE_FILE"]} service {s} image is {img}, should be {exp}')
            for f in (v.get('EXTRA_FILES') or '').split():
                if show(repo, ref, f) is None: bad(repo, f'{ref}: deploy/{e}.env EXTRA_FILES names {f}, which is not in the repo')
            if re.search(r'(PASSWORD|SECRET|TOKEN|PRIVATE)', ' '.join(v.keys())): bad(repo, f'{ref}: deploy/{e}.env looks like it holds a secret')
    if 'production' in deploys:
        tags = [t for t in (git(repo, 'tag', '--list', 'v*', '--sort=-v:refname') or '').split() if re.match(r'^v\d+\.\d+\.\d+$', t)]
        if not tags: bad(repo, 'no v1.2.3 release tag yet (live must run a tag)')
        elif subprocess.run(['git', '-C', os.path.join(CACHE, repo), 'merge-base', '--is-ancestor', tags[0], 'main']).returncode:
            bad(repo, f'newest tag {tags[0]} is not on main')
        else:
            changed = [f for f in (git(repo, 'diff', '--name-only', tags[0], 'main') or '').split()
                       if not (f.endswith('.md') or f.startswith('docs/'))]   # docs need no release
            if changed: note(repo, f'main has changes not released yet (newest tag {tags[0]}): {", ".join(changed[:4])}')

def org_repos():
    tok = os.environ.get('GH_TOKEN')
    if not tok:
        p = subprocess.run(['git', 'credential', 'fill'], input='protocol=https\nhost=github.com\n\n', capture_output=True, text=True)
        tok = next((l[9:] for l in p.stdout.splitlines() if l.startswith('password=')), None)
    if not tok: return None
    req = urllib.request.Request(f'https://api.github.com/orgs/{ORG}/repos?per_page=100', headers={'Authorization': f'Bearer {tok}'})
    try: return [r['name'] for r in json.load(urllib.request.urlopen(req, timeout=20)) if not r['archived']]
    except Exception: return None

def main():
    conf = {}
    for line in open(os.path.join(HERE, 'repos.conf'), encoding='utf-8'):
        p = line.split('#')[0].split()
        if len(p) == 3: conf[p[0]] = (p[1].split(','), [] if p[2] == '-' else p[2].split(','))
    only = sys.argv[1:]
    if not only:
        names = org_repos()
        if names is None: note('org', 'cannot list the organisation repos (no GitHub login in git), so unlisted repos are not checked')
        else:
            for n in sorted(set(names) - set(conf) - SKIP_ORG): bad(n, 'repo is not in repos.conf (add it with its deploys, or archive it)')
            for n in sorted(set(conf) - set(names)): bad(n, 'in repos.conf but not in the organisation')
    err = sync('repo-template')   # the standard workflow files are compared with the template's
    if err: bad('repo-template', f'cannot fetch ({err})'); print(f'\nSummary: {passes} passed, {warns} warnings, {fails} failed'); sys.exit(1)
    for repo, (deploys, extras) in conf.items():
        if not only or repo in only: check(repo, deploys, extras)
    print(f'\nSummary: {passes} passed, {warns} warnings, {fails} failed')
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()
