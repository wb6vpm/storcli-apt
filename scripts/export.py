#!/usr/bin/env python3
"""Fail closed before exporting a signed archive to a static file host."""
import hashlib
import os
import re
from pathlib import Path
import shutil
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


def export(repo, destination, records, fingerprint, origin):
    require(not destination.is_symlink() and destination.name == 'dist', 'Unsafe export directory')
    rows = archive.verify(repo, fingerprint)
    require(rows, 'Archive contains no published versions')
    check_tested(rows, records)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        output = Path(work)/'dist'
        shutil.copytree(repo, output, symlinks=True)
        require(archive.verify(output, fingerprint) == rows, 'Export verification failed')
        (output/'install.sh').write_bytes(render_installer(origin, output/archive.KEY))
        (output/'_headers').write_text(
            '/*\n  X-Content-Type-Options: nosniff\n'
            '  Cache-Control: no-cache, must-revalidate, no-transform\n'
            '/pool/*\n  Cache-Control: public, max-age=31536000, immutable, no-transform\n')
        (output/'404.html').write_text('<!doctype html><title>404</title>File unavailable.\n')
        if destination.exists():
            destination.rename(Path(work)/'previous')
        try:
            output.rename(destination)
        except BaseException:
            previous = Path(work)/'previous'
            if previous.exists():
                previous.rename(destination)
            raise
    return rows


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    fp = os.getenv('STORCLI_FINGERPRINT', '').strip().upper()
    if not fp or not (root/'repository').is_dir():
        raise SystemExit('Set STORCLI_FINGERPRINT and prepare a signed repository first.')
    rows = export(root/'repository', root/'dist', publish.catalog(root/'catalog.json'), fp,
                  os.getenv('STORCLI_ORIGIN', ORIGIN))
    print('Installer SHA256', hashlib.sha256((root/'dist/install.sh').read_bytes()).hexdigest())
    print('Verified and exported', len(rows), 'versions to dist/')
