#!/usr/bin/env python3
"""Prepare a signed central repository snapshot. Does not push Git or modify client machines."""
import argparse
import datetime
import fcntl
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import archive
import vendor
from vendor import require, sha

ROOT = Path(__file__).resolve().parents[1]
GLIBC = {'bionic': (2,27), 'focal': (2,31), 'jammy': (2,35),
         'noble': (2,39), 'resolute': (2,43)}
PROGRAM = 'opt/MegaRAID/storcli/storcli64'
POOL = 'pool/main/s/storcli'


def catalog(path):
    records = json.loads(path.read_text())
    require(isinstance(records,list) and records, 'Expected at least one catalog row')
    seen = set()
    for r in records:
        require(isinstance(r,dict) and set(r)-{'tested','vendor_deb_sha256','executable_sha256'}
                == {'phase','version','sha256','date'},
                'Unexpected release fields')
        require(type(r['phase']) is int and 0 < r['phase'] < 10000
                and re.fullmatch(vendor.V, r['version'])
                and re.fullmatch('[0-9a-f]{64}',r['sha256'])
                and datetime.date.fromisoformat(r['date']).isoformat()==r['date'],
                'Invalid release metadata')
        tested = r.get('tested', {})
        # New sources may be inspected before qualification. Tested revisions need both pins.
        digests = {r['sha256']}
        for key in ('vendor_deb_sha256', 'executable_sha256'):
            if tested or key in r:
                digest = r.get(key)
                require(isinstance(digest,str) and re.fullmatch('[0-9a-f]{64}',digest)
                        and digest not in digests, f'Record the verified {key} before marking builds tested')
                digests.add(digest)
        require(isinstance(tested,dict), 'Invalid test results')
        for revision, result in tested.items():
            require(re.fullmatch('[1-9][0-9]{0,3}', revision)
                    and isinstance(result,dict) and set(result)=={'sha256','suites'}
                    and isinstance(result['sha256'],str) and re.fullmatch('[0-9a-f]{64}',result['sha256'])
                    and result['sha256'] not in digests
                    and isinstance(result['suites'],list) and result['suites']
                    and all(s in GLIBC for s in result['suites'])
                    and len(set(result['suites']))==len(result['suites']), 'Invalid tested package or suite')
        keys = {r['phase'],r['version'],r['sha256']}
        require(not seen.intersection(keys), 'Duplicate release')
        seen.update(keys)
    return records


def compatibility(exe, suites):
    """Check the program without executing it. Suite approval still needs a real test."""
    elf = vendor.command('readelf','-W','-d','-l','-V','-n',exe).decode(errors='replace')
    loader = re.search(r'Requesting program interpreter: ([^]]+)',elf)
    require(not loader or loader[1]=='/lib64/ld-linux-x86-64.so.2','Unrecognized ELF loader')
    versions = [tuple(map(int,v.split('.'))) for v in re.findall(r'\bGLIBC_([0-9]+(?:\.[0-9]+)+)',elf)]
    minimum = max(versions, default=(2, 2, 5))
    for suite in suites:
        require(minimum <= GLIBC[suite], f'GLIBC requirement {minimum} exceeds {suite} baseline')
    needed = set(re.findall(r'\(NEEDED\).*?\[([^]]+)\]',elf))
    libraries = {name:'libc6' for name in ('libc.so.6','libm.so.6','librt.so.1','libdl.so.2',
                 'libpthread.so.0','libresolv.so.2','ld-linux-x86-64.so.2','libutil.so.1')}
    libraries.update({'libz.so.1':'zlib1g', 'libstdc++.so.6':'libstdc++6',
                      'libgcc_s.so.1':'libgcc-s1 | libgcc1'})
    require(not needed.difference(libraries), 'Review library dependencies: '+str(needed.difference(libraries)))
    deps = {'libc6 (>= '+'.'.join(map(str,minimum))+')'}
    deps.update(libraries[n] for n in needed if libraries[n]!='libc6')
    return ', '.join(sorted(deps))


def package(repo, scratch, binary, version, suites):
    tree = scratch/'tree'
    exe = tree/PROGRAM
    exe.parent.mkdir(parents=True)
    exe.write_bytes(binary)
    exe.chmod(0o755)
    deps = compatibility(exe, suites)
    (tree/'usr/bin').mkdir(parents=True)
    (tree/'usr/bin/storcli64').symlink_to('/'+PROGRAM)
    (tree/'DEBIAN').mkdir()
    (tree/'DEBIAN/control').write_text(
        f'Package: storcli\nVersion: {version}\nArchitecture: amd64\nSection: admin\n'
        'Priority: optional\nMaintainer: StorCLI APT <maintainer@storcli-apt.org>\n'
        f'Depends: {deps}\nInstalled-Size: {(len(binary)+1023)//1024+16}\n'
        'Description: Broadcom StorCLI command-line utility for MegaRAID controllers\n')
    for child in (tree, *tree.rglob('*')):
        if not child.is_symlink() and child.is_dir():
            child.chmod(0o755)
    name = f'{POOL}/storcli_{version}_amd64.deb'
    dest = repo/name
    require(not dest.is_symlink() and not dest.exists(),'Immutable package already exists')
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['dpkg-deb','--root-owner-group','-Zxz','-z5','--build',tree,dest],
                   env={**os.environ,'SOURCE_DATE_EPOCH':'0'},check=True,stdout=subprocess.DEVNULL)
    dest.chmod(0o644)
    require(dest.stat().st_size < 25*1024*1024,'Package exceeds Pages size limit')
    check = scratch/'unpacked'
    vendor.command('dpkg-deb','--extract',dest,check)
    require((check/PROGRAM).read_bytes()==binary and os.readlink(check/'usr/bin/storcli64')=='/'+PROGRAM,
            'Package verification failed')
    return name


def inspect(archive_path, rows, work):
    with archive_path.open('rb') as reader:
        data = reader.read(vendor.MAX+1)
    require(0<len(data)<=vendor.MAX,'Unexpected ZIP size')
    digest = sha(data)
    record = next((r for r in rows if r['sha256']==digest), None)
    require(record, 'Unknown ZIP digest. Check vendor source and update catalog.json first.')
    copy = work/'input.zip'
    copy.write_bytes(data)
    ver,binary,digest = vendor.inspect_release(copy, work)
    require(ver==record['version'], 'Signed package differs from the catalog version')
    for key, label, actual in (('vendor_deb_sha256','Broadcom .deb',digest),
                               ('executable_sha256','storcli64',sha(binary))):
        if key in record:
            require(actual == record[key], f'{label} SHA256 differs from the catalog')
        else:
            print(f'Verified {label} SHA256', actual)
    return record,binary


def publish(repo, path, records, suites, revision, fingerprint):
    """Retain every approved immutable version. Commit the finished output as one release."""
    require(not repo.is_symlink() and (not repo.exists() or repo.is_dir()),'Invalid repository path')
    require(1<=revision<10000, 'Release revision must be between 1 and 9999')
    require(suites and set(suites).issubset(GLIBC),'Explicit suite approval required')
    require(re.fullmatch('[A-F0-9]{40}',fingerprint),'Supply full release key fingerprint')
    repo.parent.mkdir(parents=True,exist_ok=True)
    with (repo.parent/'.publisher-lock').open('a') as lock, \
         tempfile.TemporaryDirectory(dir=repo.parent,prefix='.publisher-') as tmp:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        work = Path(tmp)
        draft = work/'repository'
        record,binary = inspect(path,records,work)
        version = record['version']+'-'+str(revision)
        if repo.exists():
            old = archive.verify(repo, fingerprint)
            require(all(r['version']!=version for r in old),'Immutable version. Increment --revision for a replacement.')
            shutil.copytree(repo,draft)
        else:
            old = []
            draft.mkdir()
        approved = [s for s in GLIBC if s in suites]
        name = package(draft,work,binary,version,approved)
        item = dict(version=version,upstream=record['version'],phase=record['phase'],
                    file=name,date=record['date'],source_sha256=record['sha256'],
                    sha256=sha((draft/name).read_bytes()),size=(draft/name).stat().st_size,suites=approved)
        archive.generate(draft, old+[item], fingerprint)
        new = archive.verify(draft, fingerprint)
        require(len(new)==len(old)+1 and item in new and all(row in new for row in old),
                'New repository did not preserve all packages')
        backup = work/'previous'
        if repo.exists():
            repo.rename(backup)
        try:
            draft.rename(repo)
        except BaseException:
            if backup.exists():
                backup.rename(repo)
            raise
    return item


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip',type=Path,help='Downloaded Broadcom classic StorCLI archive')
    parser.add_argument('--suites',required=True,nargs='+',choices=list(GLIBC),
                        help='Only include suites validated for this release')
    parser.add_argument('--fingerprint',required=True,type=str.upper,help='Full maintainer signing fingerprint')
    parser.add_argument('--revision',type=int,default=1)
    args = parser.parse_args()
    os.umask(0o022)
    item = publish(ROOT/'repository',args.zip,catalog(ROOT/'catalog.json'),args.suites,
                   args.revision,args.fingerprint)
    print('Signed storcli='+item['version']+' for '+', '.join(item['suites']))
    print('Signed local staging only. Verify and export to the separate deployment checkout.')


if __name__=='__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, RuntimeError) as exc:
        raise SystemExit(f'Aborted: {exc}')
