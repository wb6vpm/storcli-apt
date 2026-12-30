"""Authenticate an operator-supplied Broadcom ZIP without running its contents."""
import hashlib
import io
import os
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path

# Independently checked against P37, P38, P39 and P40. Never learn a key at runtime.
KEY_HASH = 'e1e0009b53f0138fa251ae34cf726da11208321b6ef926677c27b51c453c172b'
SIGNER = 'F16EA96DBEEDE53C72FA9D6D43CE04FB871C1697'
V = r'007\.[0-9]{4}\.[0-9]{4}(?:\.[0-9]{4})?'
M = 1024 * 1024
MAX = 120 * M

def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def command(*args, data=None):
    return subprocess.run(args, input=data or b'', check=True, timeout=50,
                          cwd='/', stdout=subprocess.PIPE, env=dict(
                          PATH='/usr/bin:/bin:/usr/sbin:/sbin',LC_ALL='C',HOME='/')).stdout


def write(path, data, mode):
    with path.open('xb') as handle:
        os.fchmod(handle.fileno(), mode)
        handle.write(data)


def signature(tmp, key, sig, deb):
    require(sha(key) == KEY_HASH, 'Broadcom key changed. Manual review required.')
    home = tmp/'verify'
    home.mkdir(mode=0o700)
    g = ['gpg','--no-options','--batch','--no-tty','--homedir',home,'--no-autostart']
    ring = home/'vendor.gpg'
    command(*g,'--dearmor','-o',ring,data=key)
    write(tmp/'vendor.sig', sig, 0o600)
    output = command(*g,'--no-default-keyring','--keyring',ring,'--no-auto-key-retrieve',
                     '--status-fd','1','--verify',tmp/'vendor.sig',deb).decode()
    states = [l.split()[1:] for l in output.splitlines() if l.startswith('[GNUPG:] ')]
    bad = {'EXPSIG','EXPKEYSIG','REVKEYSIG','KEYEXPIRED','BADSIG','ERRSIG','NO_PUBKEY','SIGEXPIRED'}
    valid = [s for s in states if s[0]=='VALIDSIG']
    require(len(valid)==1 and valid[0][1]==SIGNER and valid[0][8] in ('8','9','10')
            and any(s[0]=='GOODSIG' for s in states) and not any(s[0] in bad for s in states),
            'Unexpected or invalid Broadcom signing identity')

def payload(deb):
    # Only a single regular program plus its parent directories are supported.
    stream = command('dpkg-deb','--fsys-tarfile',deb)
    result = None
    with tarfile.open(fileobj=io.BytesIO(stream),mode='r:') as tf:
        for entry in tf:
            name = entry.name[2:] if entry.name.startswith('./') else entry.name
            if entry.isdir() and name in ('.','','opt','opt/MegaRAID','opt/MegaRAID/storcli'):
                continue
            require(result is None and entry.isfile() and name=='opt/MegaRAID/storcli/storcli64'
                    and 1024 < entry.size <= 40*M, 'Package layout changed. Manual review required.')
            result = tf.extractfile(entry).read()
    require(result and result[:6]==b'\x7fELF\x02\x01' and result[18:20]==b'\x3e\x00',
            'Expected the amd64 Linux binary')
    return result

def inspect_release(path, tmp):
    def member(name, limit):
        entries = [i for i in z.infolist() if i.filename == name]
        require(len(entries)==1 and 0 < entries[0].file_size <= limit,
                f'Unexpected archive member: {name}')
        with z.open(entries[0]) as f:
            buf = f.read(limit+1)
        require(len(buf)==entries[0].file_size, 'Invalid archive entry')
        return buf
    with zipfile.ZipFile(path) as z:
        names = [i for i in z.namelist() if re.fullmatch(
            r'(?:[^/]+/)*Ubuntu/storcli_'+V+r'_all\.deb',i)]
        require(len(names)==1, 'Expected exactly one Ubuntu classic StorCLI package')
        name = names[0]
        deb = tmp/'vendor.deb'
        write(deb,member(name,24*M),0o600)
        signature(tmp,member(name.rsplit('/',1)[0]+'/pubKey.asc',65536),
                  member(name+'.sig',65536),deb)
    def field(key):
        return command('dpkg-deb','-f',deb,key).decode().strip()
    version = field('Version')
    require(field('Package')=='storcli' and field('Architecture')=='all'
            and re.fullmatch(V,version) and name.endswith(f'/storcli_{version}_all.deb'),
            'Signed package identity, version or architecture changed')
    return version, payload(deb), sha(deb.read_bytes())
