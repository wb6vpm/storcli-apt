import json
import os
import shutil
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fixtures import ROOT, archive, publish, inputs, vendor
from export import ORIGIN, check_tested, export, render_installer, restore


class ArchiveTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Install Node.js to run release browser tests')
    def test_repository_page(self):
        subprocess.run(['node', ROOT/'tests/releases.js'], check=True, cwd=ROOT)

    def test_project_contacts(self):
        for name in ('SECURITY.md', 'README.md', 'web/index.html'):
            content = (ROOT/name).read_text()
            self.assertIn('https://github.com/wb6vpm/storcli-apt/issues', content)
            self.assertIn('https://github.com/wb6vpm/storcli-apt/security/advisories/new', content)
            self.assertNotIn('mailto:', content)

    def test_installer(self):
        installer = ROOT/'scripts/install.sh'
        subprocess.run(['bash','-n',installer],check=True)
        subprocess.run(['bash',installer,'--help'],check=True,capture_output=True)
        for arguments in ([], ['--hold'], ['--latest','--hold'], ['--version','007.3603.0000.0000-1'],
                          ['--version=007.3909.0000-1','--suite','jammy','--hold']):
            result = subprocess.run(['bash',installer,*arguments],capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'Preview only', result.stderr)
        for arguments in (['--version'], ['--version','--latest'], ['--unknown'], ['--version','4'],
                          ['--latest','--version','007.3909.0000-1'], ['--suite'], ['--version','a;ls']):
            result = subprocess.run(['bash',installer,*arguments],capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b'Preview only', result.stderr)
        for origin in ('http://example.org', 'https://a.org/hi', '', "https://a.org'"):
            with self.assertRaises(ValueError):
                render_installer(origin, installer)

    def test_exact_signer(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(subprocess, 'check_output') as invoke:
            archive.sign(b'data', 'A'*40)
            self.assertIn('A'*40+'!', invoke.call_args.args[0])
            for invalid in ('', 'B', 'A'*40, 'B'*40+'!'):
                with patch.dict(os.environ, STORCLI_SIGNING_SUBKEY=invalid):
                    with self.assertRaises(ValueError):
                        archive.sign(b'data', 'A'*40)
            with patch.dict(os.environ, STORCLI_SIGNING_SUBKEY='B'*40):
                archive.sign(b'data', 'A'*40)
                self.assertIn('B'*40+'!', invoke.call_args.args[0])
            with patch.dict(os.environ, STORCLI_PASSPHRASE_FILE='/nonexistent'):
                with self.assertRaises(ValueError):
                    archive.sign(b'data', 'A'*40)

    def test_catalog(self):
        rows = publish.catalog(ROOT/'catalog.json')
        self.assertTrue({37, 38, 39, 40}.issubset({r['phase'] for r in rows}))
        self.assertEqual(set(archive.SUITES), set(publish.GLIBC))
        self.assertEqual(ORIGIN, 'https://repo.storcli-apt.org')

    def test_executable_pin_required_for_tested_builds(self):
        row = next(r for r in publish.catalog(ROOT/'catalog.json') if r['phase']==40)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/'catalog.json'
            for value in (None, 23, '0'*63, 'Z'*64, 'F'*64, row['sha256'], row['vendor_deb_sha256'],
                          row['tested']['2']['sha256']):
                path.write_text(json.dumps([dict(row, executable_sha256=value)]))
                with self.subTest(value=value), self.assertRaises(ValueError):
                    publish.catalog(path)
            del row['executable_sha256']
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, 'executable_sha256'):
                publish.catalog(path)
            del row['tested'], row['vendor_deb_sha256']
            path.write_text(json.dumps([row]))
            self.assertEqual(publish.catalog(path), [row])

    def test_reject_unknown_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sample.zip'
            path.write_bytes(b'no')
            with self.assertRaisesRegex(ValueError,'Unknown ZIP'):
                publish.inspect(path, publish.catalog(ROOT/'catalog.json'), Path(tmp))

    def test_inspection_verifies_and_reports_vendor_hashes(self):
        with tempfile.TemporaryDirectory() as work, inputs(os.getenv('FIXTURE_GPG','gpg')) as (releases,_):
            path, record = releases[0]
            incorrect = dict(record, vendor_deb_sha256='0'*64)
            with self.assertRaisesRegex(ValueError, r'Broadcom \.deb SHA256 differs'):
                publish.inspect(path, [incorrect], Path(work))
            incorrect = dict(record, executable_sha256='0'*64)
            scratch = Path(work)/'program'
            scratch.mkdir()
            with self.assertRaisesRegex(ValueError, 'storcli64 SHA256 differs'):
                publish.inspect(path, [incorrect], scratch)
            new = {k:v for k,v in record.items() if k not in ('vendor_deb_sha256','executable_sha256','tested')}
            scratch = Path(work)/'new'
            scratch.mkdir()
            with patch('builtins.print') as report:
                source, binary = publish.inspect(path, [new], scratch)
            self.assertEqual(source, new)
            report.assert_any_call('Verified Broadcom .deb SHA256', record['vendor_deb_sha256'])
            report.assert_any_call('Verified storcli64 SHA256', vendor.sha(binary))

    def test_abi(self):
        with patch.object(vendor,'command',return_value=b'GLIBC_2.35'):
            with self.assertRaisesRegex(ValueError,'GLIBC'):
                publish.compatibility('program', ['focal'])
            self.assertIn('2.35',publish.compatibility('program',['jammy']))

    def test_download_revisions_and_limit(self):
        def row(revision):
            version = f'007.3909.0000-{revision}'
            return dict(upstream='007.3909.0000', version=version, phase=40, suites=['jammy'],
                        file=f'{archive.POOL}/storcli_{version}_amd64.deb', size=100,
                        sha256='a'*64, source_sha256='b'*64, date='2026-10-30')
        rows = [row(2), row(10), row(1)]
        rules = archive.download_redirects(rows).decode().splitlines()
        self.assertIn(f"/downloads/jammy/latest/ /{row(10)['file']} 302", rules)
        self.assertEqual(rules, archive.download_redirects(rows[::-1]).decode().splitlines())
        with self.assertRaisesRegex(ValueError, 'duplicate version'):
            archive.download_redirects([row(1), row(1)])
        many = [row(r) for r in range(1, 1000)]
        self.assertEqual(len(archive.download_redirects(many).splitlines()), 2000)
        with self.assertRaisesRegex(ValueError, '2000'):
            archive.download_redirects(many + [row(1000)])

    def test_download_headers(self):
        def matching_headers(path):
            active = False
            for line in archive.HOST_HEADERS.decode().splitlines():
                if line.startswith('/'):
                    active = fnmatchcase(path, line)
                elif active:
                    yield line.strip()
        pool = list(matching_headers('/pool/main/s/storcli/storcli_007.3909.0000-1_amd64.deb'))
        self.assertIn('Content-Disposition: attachment', pool)
        self.assertEqual([h for h in pool if h.startswith('Cache-Control:')],
                         ['Cache-Control: public, max-age=31536000, immutable, no-transform'])
        for path in ('/', '/index.html', '/catalog.js', '/releases.js', '/releases.css',
                     '/install.sh', '/dists/jammy/InRelease', '/releases.json', '/'+archive.KEY):
            self.assertIn('Cache-Control: no-cache, must-revalidate, no-transform',
                          matching_headers(path))

    def test_publish_verify_and_export(self):
        with tempfile.TemporaryDirectory() as tmp, inputs(os.getenv('FIXTURE_GPG','gpg')) as (releases,fp):
            root = Path(tmp)
            repo = root/'repository'
            first, second = releases
            records = [r for _,r in releases]
            r1 = publish.publish(repo,first[0],records,['bionic','jammy'],1,fp)
            self.assertIn(b'Maintainer: StorCLI APT <maintainer@storcli-apt.org>\n',
                          archive.indices(repo,[r1])['jammy'])
            shutil.copytree(repo,root/'older')
            with self.assertRaisesRegex(ValueError,'Immutable'):
                publish.publish(repo,first[0],records,['bionic'],1,fp)
            r2 = publish.publish(repo,second[0],records,['jammy'],1,fp)
            self.assertEqual([r2,r1],archive.verify(repo,fp))
            self.assertNotIn(r2['version'].encode(),archive.indices(repo,[r2,r1])['bionic'])
            with self.assertRaisesRegex(ValueError,'trusted primary'):
                archive.verify(repo,'0'*40)
            with self.assertRaisesRegex(ValueError,'synthetic fixture'):
                export(repo,root/'dist',publish.catalog(ROOT/'catalog.json'),fp,'https://repo.example.org')
            self.assertFalse((root/'dist').exists())
            records = [dict(row, tested={}) for row in records]
            with self.assertRaisesRegex(ValueError,'Untested'):
                check_tested([r1], records)
            for source, package in zip(records, [r1, r2]):
                source['tested']['1'] = dict(sha256=package['sha256'], suites=package['suites'])
            for changes in [dict(suites=['noble']), dict(sha256='a'*64),
                            dict(version=r1['upstream']+'-2')]:
                with self.assertRaisesRegex(ValueError,'Untested'):
                    check_tested([dict(r1, **changes)], records)
            check_tested([dict(r1, suites=['jammy'])], records)
            incorrect = [dict(records[0], executable_sha256='0'*64), records[1]]
            with self.assertRaisesRegex(ValueError, 'storcli64 SHA256 differs'):
                export(repo, root/'dist', incorrect, fp, ORIGIN)
            self.assertFalse((root/'dist').exists())
            # A normal source commit must not pick up staged packages or signatures.
            shutil.copyfile(ROOT/'.gitignore', root/'.gitignore')
            subprocess.run(['git','init','-q'],cwd=root,check=True)
            subprocess.run(['git','check-ignore','-q','repository/releases.json'],cwd=root,check=True)
            self.assertFalse(subprocess.check_output(
                ['git','ls-files','--others','--exclude-standard','--','repository/'],cwd=root))
            self.assertEqual([r2,r1],export(repo,root/'dist',records,fp,'https://repo.example.org'))
            self.assertTrue((root/'dist'/r1['file']).exists())
            script = (root/'dist/install.sh').read_bytes()
            self.assertIn(b'https://repo.example.org',script)
            self.assertIn(vendor.sha((repo/archive.KEY).read_bytes()).encode(),script)
            self.assertNotIn(b'@KEY_SHA256@',script)
            self.deployment_roundtrip(root, repo, records, fp, [r2,r1])
            (repo/r2['file']).write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'Package changed'):
                export(repo,root/'dist',records,fp,'https://repo.example.org')
            self.assertGreater((root/'dist'/r2['file']).stat().st_size,8)

    def deployment_roundtrip(self, root, repo, records, fp, rows):
        checkout = root/'deployment'
        checkout.mkdir()
        git = ['git','-C',str(checkout),'-c','user.name=Fixture','-c','user.email=test@example.org',
               '-c','commit.gpgsign=false']
        def run(*args):
            return subprocess.check_output([*git,*args])
        def deploy(stage):
            return export(stage,checkout,records,fp,ORIGIN,deployment=True)
        run('init','-q')
        with self.assertRaisesRegex(ValueError,'separate'):
            deploy(repo)
        (checkout/'.storcli-apt-repo').write_text('storcli-apt-repo-v1\n')
        run('add','.storcli-apt-repo')
        run('commit','-qm','Initialize private deployment')
        self.assertEqual(deploy(root/'older'),rows[1:])
        with self.assertRaisesRegex(ValueError,'local deployment'):
            deploy(repo)
        run('add','public')
        run('commit','-qm','First release')
        self.assertEqual(deploy(repo),rows)
        run('add','-A','public')
        run('commit','-qm','Second release')
        with self.assertRaisesRegex(ValueError,'remove or replace'):
            deploy(root/'older')
        public = checkout/'public'
        self.assertEqual(archive.verify(public,fp,deployed=True),rows)
        self.assertEqual((public/'install.sh').read_bytes(),render_installer(ORIGIN,public/archive.KEY))
        latest, older = rows
        for asset in archive.PAGE_ASSETS:
            self.assertEqual((public/asset).read_bytes(), (ROOT/'web'/asset).read_bytes())
        catalog = (public/'catalog.js').read_text()
        page = json.loads(catalog.removeprefix('window.repository = ').removesuffix(';\n'))
        self.assertFalse(page['preview'] or page['previewPackages'])
        self.assertEqual(page['origin'], ORIGIN)
        self.assertEqual(page['guide'], 'https://storcli-apt.org/')
        self.assertEqual(page['systems'], archive.SYSTEMS)
        sources = {r['version']:r for r in records}
        self.assertEqual(len(page['rows']), len(rows))
        for entry, signed in zip(page['rows'], rows):
            for key in ('vendor_deb_sha256','executable_sha256'):
                self.assertEqual(entry.pop(key), sources[signed['upstream']][key])
            self.assertEqual(entry, {k:v for k,v in signed.items() if k not in ('file','size')})
        bad = dict(sources)
        bad[latest['upstream']] = dict(bad[latest['upstream']], vendor_deb_sha256=latest['sha256'])
        with self.assertRaisesRegex(ValueError, 'Broadcom'):
            archive.release_files(rows, bad, ORIGIN)
        bad[latest['upstream']] = dict(sources[latest['upstream']], executable_sha256=latest['sha256'])
        with self.assertRaisesRegex(ValueError, 'storcli64'):
            archive.release_files(rows, bad, ORIGIN)
        routes = public/'_redirects'
        actual = routes.read_text().splitlines()
        # Only Jammy has the newer release. Other suites must have no aliases.
        expected = [f"/downloads/{suite}/{name}{slash} /{row['file']} 302"
                    for suite, name, row in [('bionic', 'latest', older),
                                             ('bionic', older['version'], older),
                                             ('jammy', 'latest', latest),
                                             ('jammy', older['version'], older),
                                             ('jammy', latest['version'], latest)]
                    for slash in ('', '/')]
        self.assertCountEqual(actual, expected)
        for name, altered in [('_redirects', routes.read_bytes().replace(
                older['file'].encode(), latest['file'].encode(), 1)),
                ('_headers', b'/*\n  Cache-Control: public\n')]:
            original = (public/name).read_bytes()
            (public/name).write_bytes(altered)
            with self.assertRaisesRegex(ValueError, name):
                archive.verify(public,fp,deployed=True)
            (public/name).write_bytes(original)
        with self.assertRaisesRegex(ValueError,'Unexpected file'):
            archive.verify(public,fp)
        self.assertEqual(restore(checkout,root/'restored',records,fp),rows)
        for name in archive.HOST_FILES:
            self.assertFalse((root/'restored'/name).exists())
        self.assertEqual(archive.verify(root/'restored',fp),rows)
        # A pre-homepage checkout can be upgraded on the next export.
        for name in archive.HOST_FILES - archive.OLD_HOST_FILES:
            (public/name).unlink()
        (public/'_headers').write_bytes(archive.OLD_HEADERS)
        run('add','-A','public')
        run('commit','-qm','Simulate pre-0.6 snapshot')
        self.assertEqual(deploy(repo),rows)
        self.assertEqual((public/'catalog.js').read_text(), catalog)
        run('add','-A','public')
        run('commit','-qm','Upgrade to repository homepage')
        with self.assertRaisesRegex(ValueError,'already exists'):
            restore(checkout,root/'restored',records,fp)
        (public/'stray.txt').write_text('unexpected')
        run('add','public')
        run('commit','-qm','Unrecognized file')
        with self.assertRaisesRegex(ValueError,'Unexpected file'):
            restore(checkout,root/'invalid',records,fp)
        self.assertFalse((root/'invalid').exists())
