#!/usr/bin/env python3
"""Fail closed before exporting a signed archive to a static file host."""
import argparse
import fcntl
import hashlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

import archive
import publish
from vendor import require

ORIGIN = 'https://repo.storcli-apt.org'


def check_tested(rows, records):
    # Staging can include new candidates. Export only the exact builds tested on each suite.
    sources = {r['version']: r for r in records}
    for row in rows:
        source = sources.get(row['upstream'])
        require(source and source['sha256'] == row['source_sha256']
                and all(source[k] == row[k] for k in ('phase','date')),
                'Unknown source archive or synthetic fixture')
        revision = row['version'].rsplit('-', 1)[1]
        report = source.get('tested', {}).get(revision)
        require(report and row['sha256'] == report['sha256']
                and set(row['suites']).issubset(report['suites']),
                'Untested package or Ubuntu suite: '+row['version'])


def render_installer(origin, key):
    require(re.fullmatch(r'https://(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,63}', origin),
            'Set STORCLI_ORIGIN to the canonical HTTPS host with no path or trailing slash')
    template = Path(__file__).with_name('install.sh').read_bytes()
    require(template.count(b'@ORIGIN@') == template.count(b'@KEY_SHA256@') == 1,
            'Invalid installer template')
    digest = hashlib.sha256(key.read_bytes()).hexdigest()
    return template.replace(b'@ORIGIN@', origin.encode()).replace(b'@KEY_SHA256@', digest.encode())


def deployment_root(path):
    """Only update a clean, explicitly selected deployment checkout."""
    path = Path(os.path.abspath(path))
    marker = path/'.storcli-apt-repo'
    require(path.is_dir() and path.resolve() == path and (path/'.git').exists()
            and marker.is_file() and not marker.is_symlink()
            and marker.read_bytes() == b'storcli-apt-repo-v1\n',
            'Expected the separate storcli-apt-repo Git checkout')
    git = ['git', '-C', str(path)]
    require(Path(subprocess.check_output([*git, 'rev-parse', '--show-toplevel'],
                                         text=True).rstrip('\n')) == path,
            'Use the deployment checkout root')
    subprocess.run([*git, 'ls-files', '--error-unmatch', '--', marker.name],
                   stdout=subprocess.DEVNULL, check=True)
    require(not subprocess.check_output([*git, 'status', '--porcelain', '--untracked-files=all']),
            'Review or commit local deployment changes first')
    public = path/'public'
    require(not public.is_symlink() and (not public.exists() or public.is_dir()),
            'Invalid public directory')
    return public


def verify_release(repo, records, fingerprint, *, deployed=False):
    rows = archive.verify(repo, fingerprint, deployed=deployed)
    require(rows, 'Archive contains no published versions')
    check_tested(rows, records)
    archive.verify_executables(repo, rows, {item['version']: item for item in records})
    return rows


def restore(checkout, repo, records, fingerprint):
    """Reconstruct staging on a fresh release machine. Never import hosting extras."""
    public = deployment_root(checkout)
    require(not repo.exists() and not repo.is_symlink(), 'Local staging already exists')
    rows = verify_release(public, records, fingerprint, deployed=True)
    with tempfile.TemporaryDirectory(dir=repo.parent, prefix='.publisher-') as work:
        stage = Path(work)/'repository'
        shutil.copytree(public, stage, symlinks=True, ignore=shutil.ignore_patterns(*archive.HOST_FILES))
        require(archive.verify(stage, fingerprint) == rows, 'Staging verification failed')
        stage.rename(repo)
    return rows


def export(repo, destination, records, fingerprint, origin, *, deployment=False):
    if deployment:
        destination = deployment_root(destination)
    else:
        require(not destination.is_symlink() and destination.name == 'dist', 'Unsafe export directory')
    rows = verify_release(repo, records, fingerprint)
    if deployment and destination.exists():
        previous = verify_release(destination, records, fingerprint, deployed=True)
        require(all(row in rows for row in previous), 'Refusing to remove or replace a published version')
        require((destination/archive.KEY).read_bytes() == (repo/archive.KEY).read_bytes(),
                'Archive key changed. Review key rotation separately.')
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix='.publisher-') as work:
        output = Path(work)/'next'
        shutil.copytree(repo, output, symlinks=True)
        require(archive.verify(output, fingerprint) == rows, 'Export verification failed')
        (output/'install.sh').write_bytes(render_installer(origin, output/archive.KEY))
        (output/'_headers').write_bytes(archive.HOST_HEADERS)
        (output/'_redirects').write_bytes(archive.download_redirects(rows))
        (output/'404.html').write_text('<!doctype html><title>404</title>File unavailable.\n')
        page = archive.release_files(rows, {item['version']: item for item in records}, origin)
        for name, body in page.items():
            (output/name).write_bytes(body)
        require(archive.verify(output, fingerprint, deployed=True) == rows, 'Invalid deployment tree')
        require(all((output/name).read_bytes() == body for name, body in page.items()),
                'Repository page changed during export')
        if destination.exists():
            destination.rename(Path(work)/'previous')
        try:
            output.rename(destination)
        except BaseException:
            if (Path(work)/'previous').exists():
                (Path(work)/'previous').rename(destination)
            raise
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument('--deployment', type=Path, metavar='CHECKOUT',
                        help='Write public/ in a clean storcli-apt-repo checkout. Default is local dist/.')
    target.add_argument('--restore', type=Path, metavar='CHECKOUT',
                        help='Restore signed staging from a clean deployment checkout before publishing.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    repo = root/'repository'
    fp = os.getenv('STORCLI_FINGERPRINT', '').strip().upper()
    require(re.fullmatch('[0-9A-F]{40}', fp), 'Set STORCLI_FINGERPRINT to the trusted primary fingerprint')
    records = publish.catalog(root/'catalog.json')
    with (root/'.publisher-lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.restore:
            rows = restore(args.restore, repo, records, fp)
            print('Restored', len(rows), 'versions to ignored local staging.')
            return
        require(repo.is_dir(), 'Prepare a signed repository first.')
        rows = export(repo, args.deployment or root/'dist', records, fp,
                      os.getenv('STORCLI_ORIGIN', ORIGIN), deployment=args.deployment is not None)
        dest = args.deployment/'public' if args.deployment else root/'dist'
        print('Installer SHA256', hashlib.sha256((dest/'install.sh').read_bytes()).hexdigest())
        print('Verified and exported', len(rows), 'versions to', dest)
        print('Nothing was committed or pushed.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, RuntimeError) as exc:
        raise SystemExit(f'Aborted: {exc}')
