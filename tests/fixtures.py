"""Two disposable signed APT snapshots. Never put these test packages on real hosts."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import archive
import publish
import vendor


def key(tool, label):
    user = ('Key-Type: RSA\nKey-Length: 2048\nKey-Usage: sign\nName-Real: Test '+label+
            '\nExpire-Date: 1d\n%no-protection\n%commit\n').encode()
    if b'GnuPG) 1.' in sp.check_output([tool,'--version']):
        user = user.replace(b'%no-protection\n',b'')
    sp.run([tool,'--no-options','--batch','--gen-key'],check=True,input=user)
    listing = sp.check_output([tool,'--with-colons','--fingerprint','--list-keys','Test '+label])
    return next(line.split(':')[9] for line in listing.decode().splitlines() if line.startswith('fpr:'))


def fake_zip(temp, row, tool, fp, pubkey):
    name = 'storcli_'+row['version']+'_all.deb'
    folder = temp/row['version']
    exe = folder/publish.PROGRAM
    exe.parent.mkdir(parents=True)
    sp.run(['cc','-s','-static','-x','c','-','-o',exe],input=(
        '#include <stdio.h>\nint main(void){puts("TEST ONLY. No controller access. Fixture '
        +row['version']+'");return 1;}\n').encode(),check=True)
    exe.chmod(0o775)
    (folder/'DEBIAN').mkdir()
    (folder/'DEBIAN/control').write_text('Package: storcli\nVersion: '+row['version']+
        '\nArchitecture: all\nDescription: Synthetic test\nMaintainer: Test <fixture@example.invalid>\n')
    (folder/'DEBIAN/preinst').write_text('#!/bin/sh\nexit 99\n')
    (folder/'DEBIAN/preinst').chmod(0o755)
    sp.run(['dpkg-deb','--root-owner-group','-Zxz','--build',folder,temp/name],check=True)
    signature = sp.check_output([tool,'--batch','--local-user',fp,'--digest-algo','SHA256',
                                   '--detach-sign','--output','-',temp/name])
    path=temp/(name+'.zip')
    with zipfile.ZipFile(path,'x') as zipfile_handle:
        zipfile_handle.write(temp/name,'test/Ubuntu/'+name)
        zipfile_handle.writestr('test/Ubuntu/pubKey.asc',pubkey)
        zipfile_handle.writestr('test/Ubuntu/'+name+'.sig',signature)
    return path,dict(row,sha256=vendor.sha(path.read_bytes()), executable_sha256=vendor.sha(exe.read_bytes()),
                     vendor_deb_sha256=vendor.sha((temp/name).read_bytes()))


@contextlib.contextmanager
def inputs(tool='gpg'):
    with tempfile.TemporaryDirectory() as work, patch.dict(os.environ,GNUPGHOME=work):
        work=Path(work)
        try:
            publisher = key(tool,'publisher')
            signer = key(tool,'vendor')
            pub = sp.check_output([tool,'--armor','--export',signer])
            catalog = publish.catalog(ROOT/'catalog.json')
            releases=[fake_zip(work,next(r for r in catalog if r['phase']==phase),tool,signer,pub)
                      for phase in (37,40)]
            with patch.object(archive,'SIGN_TOOL',tool),patch.object(vendor,'KEY_HASH',vendor.sha(pub)), \
                 patch.object(vendor,'SIGNER',signer):
                yield releases,publisher
        finally:
            if shutil.which('gpgconf'):
                sp.run(['gpgconf','--kill','gpg-agent'],capture_output=True)


def snapshots(target, tool='gpg'):
    target=target.resolve()
    first,second = (target/d/'repository' for d in ('first','second'))
    if first.exists() or second.exists():
        raise FileExistsError('Use a fresh build directory for fixtures.')
    with inputs(tool) as (releases,fp):
        first_input,second_input = releases
        publish.publish(first, first_input[0],[first_input[1]], archive.SUITES,1,fp)
        shutil.copytree(first,second)
        publish.publish(second,second_input[0],[second_input[1]],archive.SUITES,1,fp)
        print('Temporary fixture key',fp)
        print('Signed test snapshots only', target)


if __name__=='__main__':
    snapshots(ROOT/'build')
