import os
import shutil
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fixtures import ROOT, archive, publish, inputs, vendor
from export import ORIGIN, check_tested, export, render_installer


class ArchiveTests(unittest.TestCase):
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

    def test_catalog(self):
        rows = publish.catalog(ROOT/'catalog.json')
        self.assertTrue({37, 38, 39, 40}.issubset({r['phase'] for r in rows}))
        self.assertEqual(set(archive.SUITES), set(publish.GLIBC))
        self.assertEqual(ORIGIN, 'https://repo.storcli-apt.org')

    def test_reject_unknown_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sample.zip'
            path.write_bytes(b'no')
            with self.assertRaisesRegex(ValueError,'Unknown ZIP'):
                publish.inspect(path, publish.catalog(ROOT/'catalog.json'), Path(tmp))

    def test_abi(self):
        with patch.object(vendor,'command',return_value=b'GLIBC_2.35'):
            with self.assertRaisesRegex(ValueError,'GLIBC'):
                publish.compatibility('program', ['focal'])
            self.assertIn('2.35',publish.compatibility('program',['jammy']))

    def test_publish_verify_and_export(self):
        with tempfile.TemporaryDirectory() as tmp, inputs(os.getenv('FIXTURE_GPG','gpg')) as (releases,fp):
            root = Path(tmp)
            repo = root/'repository'
            first, second = releases
            records = [r for _,r in releases]
            r1 = publish.publish(repo,first[0],records,['bionic','jammy'],1,fp)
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
            # A fresh hosting checkout must contain all signatures and package files.
            shutil.copyfile(ROOT/'.gitignore', root/'.gitignore')
            subprocess.run(['git','init','-q'],cwd=root,check=True)
            subprocess.run(['git','add','--','repository/'],cwd=root,check=True)
            tracked = subprocess.check_output(['git','ls-files'],cwd=root).decode().splitlines()
            self.assertEqual(set(tracked), {str(p.relative_to(root)) for p in repo.rglob('*') if p.is_file()})
            self.assertEqual([r2,r1],export(repo,root/'dist',records,fp,'https://repo.example.org'))
            self.assertTrue((root/'dist'/r1['file']).exists())
            script = (root/'dist/install.sh').read_bytes()
            self.assertIn(b'https://repo.example.org',script)
            self.assertIn(vendor.sha((repo/archive.KEY).read_bytes()).encode(),script)
            self.assertNotIn(b'@KEY_SHA256@',script)
            (repo/r2['file']).write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'Package changed'):
                export(repo,root/'dist',records,fp,'https://repo.example.org')
            self.assertGreater((root/'dist'/r2['file']).stat().st_size,8)
