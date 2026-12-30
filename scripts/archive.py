"""Build and validate a staged, signed Ubuntu APT archive. No network access."""
from datetime import date
from email.utils import formatdate, parsedate_to_datetime
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

SIGN_TOOL = "gpg"
SYSTEMS = {"18.04": "bionic", "20.04": "focal", "22.04": "jammy",
           "24.04": "noble", "26.04": "resolute"}
SUITES = tuple(SYSTEMS.values())
KEY = "storcli-archive-keyring.gpg"
CATALOG = "releases.json"
PAGE_ASSETS = ("index.html", "releases.css", "releases.js", "logo.svg")
OLD_HOST_FILES = frozenset(("install.sh", "_headers", "_redirects", "404.html"))
HOST_FILES = OLD_HOST_FILES.union(PAGE_ASSETS, ("catalog.js",))
MAX_REDIRECTS = 2000
# Pages combines headers from matching patterns, so keep cache rules disjoint.
OLD_HEADERS = (
    "/*\n  X-Content-Type-Options: nosniff\n"
    + "".join(f"/{path}\n  Cache-Control: no-cache, must-revalidate, no-transform\n"
              for path in ("dists/*", KEY, CATALOG, CATALOG + ".asc", "install.sh", "404.html"))
    + "/pool/*\n  Cache-Control: public, max-age=31536000, immutable, no-transform\n"
    "  Content-Disposition: attachment\n"
).encode("ascii")
HOST_HEADERS = OLD_HEADERS.replace(
    b"/*\n", b"/*\n  Referrer-Policy: no-referrer\n"
    b"  Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; "
    b"img-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'\n", 1
) + "".join(f"/{path}\n  Cache-Control: no-cache, must-revalidate, no-transform\n"
            for path in ("", *PAGE_ASSETS, "catalog.js")).encode("ascii")
POOL = "pool/main/s/storcli"
INDEX = "main/binary-amd64"
FIELDS = {"version", "upstream", "phase", "suites", "file", "sha256", "size", "date", "source_sha256"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_root(repo, fingerprint):
    require(repo.is_dir() and repo.resolve() == repo, "Supply a real absolute repository directory")
    require(re.fullmatch(r"[0-9A-F]{40}", fingerprint), "Use the full primary key fingerprint")
    for directory, names, files in os.walk(repo):
        for name in names + files:
            p = Path(directory) / name
            require(not p.is_symlink() and (p.is_file() or p.is_dir()), f"Unexpected link or device: {p}")


def order(row):
    return tuple(map(int, row["upstream"].split("."))), int(row["version"].rsplit("-", 1)[1])


def validate(rows):
    require(type(rows) is list, "Expected a release list")
    seen = set()
    for r in rows:
        require(type(r) is dict and set(r) == FIELDS, "Unexpected release fields")
        require(all(type(r[k]) is str for k in FIELDS - {"phase", "suites", "size"}),
                "Invalid release field type")
        v = r["version"]
        require(v not in seen and re.fullmatch(r"007\.[0-9]{4}\.[0-9]{4}(?:\.[0-9]{4})?", r["upstream"])
                and re.fullmatch(re.escape(r["upstream"]) + r"-[1-9][0-9]*", v),
                f"Invalid or duplicate version {v}")
        seen.add(v)
        require(r["file"] == f"{POOL}/storcli_{v}_amd64.deb", "Unexpected pool path")
        require(type(r["phase"]) is int and r["phase"] > 0 and
                type(r["size"]) is int and 0 < r["size"] <= 64 * 1024**2, "Invalid phase or size")
        require(all(re.fullmatch("[0-9a-f]{64}", r[k]) for k in ("sha256", "source_sha256")),
                "Invalid SHA256 value")
        suites = r["suites"]
        require(type(suites) is list and suites and all(s in SUITES for s in suites)
                and len(suites) == len(set(suites)), "Invalid suite list")
        require(date.fromisoformat(r["date"]).isoformat() == r["date"], "Invalid release date")
    return sorted(rows, key=order, reverse=True)


def download_redirects(rows):
    """Derive exact download paths from the same releases as each APT index."""
    # Only dotted numeric upstream versions and integer revisions pass validation.
    # Their numeric tuple order matches dpkg, including revisions such as 2 and 10.
    newest_first = validate(rows)
    rules = []
    for suite in SUITES:
        eligible = [row for row in newest_first if suite in row["suites"]]
        if not eligible:
            continue
        for name, row in [("latest", eligible[0])] + [(r["version"], r) for r in eligible]:
            path = f"/downloads/{suite}/{name}"
            for suffix in ("", "/"):
                rules.append(f"{path}{suffix} /{row['file']} 302\n")
        require(len(rules) <= MAX_REDIRECTS, "Exceeded the 2000 static redirect limit")
    return "".join(rules).encode("ascii")


def verify_executables(repo, rows, items):
    """Check the program inside each signed package without installing or running it."""
    for row in rows:
        content = (repo / row["file"]).read_bytes()
        require(sha(content) == row["sha256"], "Package changed during verification")
        raw = subprocess.check_output(["dpkg-deb", "--fsys-tarfile", "-"], input=content, timeout=50)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as package:
            matches = [f for f in package if f.name.removeprefix("./") == "opt/MegaRAID/storcli/storcli64"]
            require(len(matches) == 1 and matches[0].isfile() and matches[0].mode & 0o111,
                    "Expected one regular storcli64 executable")
            actual = sha(package.extractfile(matches[0]).read())
        require(actual == items[row["upstream"]].get("executable_sha256"),
                "Package storcli64 SHA256 differs from the catalog: " + row["version"])


def release_files(rows, items, origin):
    """Render the host root from signed APT rows and reviewed Broadcom digests."""
    web = Path(__file__).resolve().parents[1] / "web"
    files = {}
    for name in PAGE_ASSETS:
        path = web / name
        require(path.is_file() and path.resolve() == path, f"Unsafe release page asset: {name}")
        files[name] = path.read_bytes()
    published = []
    for row in validate(rows):
        item = items.get(row["upstream"])
        require(item and item["sha256"] == row["source_sha256"]
                and all(item[k] == row[k] for k in ("phase", "date")), "Release source mismatch")
        vendor = item.get("vendor_deb_sha256")
        require(isinstance(vendor, str) and re.fullmatch("[0-9a-f]{64}", vendor)
                and vendor not in (row["sha256"], row["source_sha256"]),
                "Missing or invalid original Broadcom .deb SHA-256")
        executable = item.get("executable_sha256")
        require(isinstance(executable, str) and re.fullmatch("[0-9a-f]{64}", executable)
                and executable not in (row["sha256"], row["source_sha256"], vendor),
                "Missing or invalid storcli64 SHA-256")
        published.append(dict(version=row["version"], upstream=row["upstream"], phase=row["phase"],
                              date=row["date"], suites=row["suites"], sha256=row["sha256"],
                              source_sha256=row["source_sha256"], vendor_deb_sha256=vendor,
                              executable_sha256=executable))
    data = dict(rows=published, systems=SYSTEMS, origin=origin, guide="https://storcli-apt.org/",
                preview=False, previewPackages=False)
    files["catalog.js"] = b"window.repository = " + serialize(data).rstrip() + b";\n"
    return files


def record(repo, row):
    path = repo / row["file"]
    require(path.is_file() and path.stat().st_size == row["size"] and
            sha(path.read_bytes()) == row["sha256"], f"Package changed or absent: {path}")
    raw = subprocess.check_output(["dpkg-deb", "-f", path]).decode("utf-8").rstrip("\n")
    fields = {}
    for line in raw.split("\n"):
        require(line and "\r" not in line and "\0" not in line, "Invalid package control record")
        if line[0] in " \t":
            continue
        field, colon, value = line.partition(":")
        key = field.lower()
        require(colon and re.fullmatch("[a-z0-9-]+", key) and key not in fields and
                key not in ("filename", "size", "sha256", "sha512", "md5sum", "sha1"),
                f"Invalid package field: {field}")
        fields[key] = value.strip()
    require(fields.get("package") == "storcli" and fields.get("version") == row["version"]
            and fields.get("architecture") == "amd64", "Unexpected package identity")
    return (raw + f"\nFilename: {row['file']}\nSize: {row['size']}\nSHA256: {row['sha256']}\n\n").encode()


def indices(repo, rows):
    records = [(row["suites"], record(repo, row)) for row in rows]
    return {suite: b"".join(data for suites, data in records if suite in suites) for suite in SUITES}


def release(suite, stamp, packages, compressed):
    return (f"Origin: StorCLI-APT\nLabel: StorCLI-APT\nSuite: {suite}\nCodename: {suite}\n"
            f"Date: {stamp}\nArchitectures: amd64\nComponents: main\nAcquire-By-Hash: yes\n"
            f"SHA256:\n {sha(packages)} {len(packages)} {INDEX}/Packages\n"
            f" {sha(compressed)} {len(compressed)} {INDEX}/Packages.gz\n").encode()


def sign(data, fingerprint, inline=False):
    flags = ["--clearsign"] if inline else ["--armor", "--detach-sign"]
    sub = os.environ.get("STORCLI_SIGNING_SUBKEY")
    secret = os.environ.get("STORCLI_PASSPHRASE_FILE")
    require(not secret or sub, "Automated signing requires an explicit subkey")
    if sub is not None:
        require(re.fullmatch("[0-9A-F]{40}", sub) and sub != fingerprint,
                "Use a signing subkey fingerprint distinct from the primary")
    # The exclamation mark disables GnuPG's automatic signing-key selection.
    args = [SIGN_TOOL, "--no-options", "--batch", "--local-user", (sub or fingerprint) + "!",
            "--digest-algo", "SHA256", "--output", "-"]
    if secret:
        path = Path(secret)
        require(path.is_absolute() and path.resolve() == path and path.is_file()
                and path.stat().st_uid == os.geteuid() and not (path.stat().st_mode & 0o077)
                and 0 < path.stat().st_size <= 4096, "Invalid signing credential file")
        args += ["--pinentry-mode", "loopback", "--passphrase-file", str(path)]
    return subprocess.check_output([*args, *flags], input=data)


def verifier(repo, fingerprint, home):
    # Use a disposable keyring so verification never writes to the published key.
    ring = Path(home) / "public.gpg"
    ring.write_bytes((repo / KEY).read_bytes())
    args = ["gpg", "--no-options", "--batch", "--homedir", home,
            "--no-default-keyring", "--keyring", ring]
    if b"GnuPG) 1." in subprocess.check_output(["gpg", "--version"]).splitlines()[0]:
        args.extend(["--keyserver-options", "no-auto-key-retrieve"])
    else:
        args.extend(["--no-auto-key-retrieve", "--no-autostart"])
    listing = subprocess.check_output([*args, "--with-colons", "--fingerprint", "--list-keys"],
                                      stderr=subprocess.PIPE)
    lines = [s.split(":") for s in listing.decode().splitlines()]
    primaries = [lines[i+1][9] for i, s in enumerate(lines) if s[0] == "pub"]
    require(primaries == [fingerprint], "Keyring must contain exactly the trusted primary key")

    def check(signature, source=None):
        flags = ["--decrypt", signature] if source is None else ["--verify", signature, source]
        result = subprocess.run([*args, "--status-fd", "2", *flags], capture_output=True)
        signals = [s.split()[1:] for s in result.stderr.decode(errors="replace").splitlines()
                   if s.startswith("[GNUPG:] ")]
        valid = [s for s in signals if s[0] == "VALIDSIG"]
        require(result.returncode == 0 and len(valid) == 1 and fingerprint in (valid[0][1], valid[0][-1])
                and valid[0][8] in ("8", "9", "10") and any(s[0] == "GOODSIG" for s in signals)
                and not any(s[0] in ("EXPSIG","EXPKEYSIG","REVKEYSIG","BADSIG","ERRSIG",
                                     "KEYEXPIRED","SIGEXPIRED") for s in signals),
                f"Invalid release signature: {signature}")
        return result.stdout
    return check


def catalog(repo, check):
    check(repo / (CATALOG + ".asc"), repo / CATALOG)
    raw = (repo / CATALOG).read_bytes()
    rows = validate(json.loads(raw))
    require(raw == serialize(rows), "Release catalog is not canonical")
    return rows


def serialize(rows):
    return (json.dumps(rows, indent=2, sort_keys=True) + "\n").encode()


def verify(repo: Path, fingerprint: str, *, deployed=False):
    """Verify the signed APT files. Hosting extras are allowlisted, not signed by APT."""
    fingerprint = fingerprint.upper()
    check_root(repo, fingerprint)
    with tempfile.TemporaryDirectory() as home:
        check = verifier(repo, fingerprint, home)
        rows = catalog(repo, check)
        expected = {repo / KEY, repo / CATALOG, repo / (CATALOG + ".asc")}
        if deployed:
            # A complete pre-0.6 export can still be restored or upgraded. Never
            # require old snapshots to contain the current publisher's templates.
            headers = repo / "_headers"
            legacy = headers.is_file() and headers.read_bytes() == OLD_HEADERS
            expected.update(repo / name for name in (OLD_HOST_FILES if legacy else HOST_FILES))
            for name, content in (("_redirects", download_redirects(rows)),
                                  ("_headers", OLD_HEADERS if legacy else HOST_HEADERS)):
                path = repo / name
                require(path.is_file() and path.read_bytes() == content, f"Invalid deployment {name}")
        expected.update(repo / r["file"] for r in rows)
        for suite, packages in indices(repo, rows).items():
            base = repo / "dists" / suite
            clear, detached, inline = [base / f for f in ("Release", "Release.gpg", "InRelease")]
            check(detached, clear)
            signed = check(inline)
            require(signed == clear.read_bytes(), f"Release signatures disagree for {suite}")
            stamp = re.search(rb"(?m)^Date: (.+)$", signed)
            require(stamp and parsedate_to_datetime(stamp[1].decode()), "Missing release date")
            compressed = (base / INDEX / "Packages.gz").read_bytes()
            require(signed == release(suite, stamp[1].decode(), packages, compressed),
                    f"Release metadata mismatch for {suite}")
            require(gzip.decompress(compressed) == packages, f"Compressed index mismatch for {suite}")
            expected.update((clear, detached, inline))
            for suffix, data in (("", packages), (".gz", compressed)):
                index = base / INDEX / ("Packages" + suffix)
                alias = base / INDEX / "by-hash/SHA256" / sha(data)
                require(index.read_bytes() == alias.read_bytes() == data, f"Damaged index: {index}")
                expected.update((index, alias))
        require({p for p in repo.rglob("*") if p.is_file()} == expected,
                "Unexpected file in signed repository")
        return rows


def generate(repo: Path, rows: list, fingerprint: str):
    """Sign a private staging directory. Promote it only after this returns successfully."""
    fingerprint = fingerprint.upper()
    check_root(repo, fingerprint)
    rows = validate(rows)
    require({p for p in repo.iterdir()} <= {repo / n for n in ("pool", "dists", KEY, CATALOG, CATALOG+".asc")},
            "Unexpected top-level content")
    require({p for p in (repo / "pool").rglob("*") if p.is_file()} == {repo / r["file"] for r in rows},
            "Unexpected or missing pool file")
    if (any((repo / name).exists() for name in (KEY, CATALOG, CATALOG + ".asc"))
            or any((repo / "dists").rglob("*"))):
        with tempfile.TemporaryDirectory() as home:
            previous = catalog(repo, verifier(repo, fingerprint, home))
            require(all(r in rows for r in previous), "Published releases cannot be removed or replaced")
    prepared = indices(repo, rows)
    public = subprocess.check_output([SIGN_TOOL, "--no-options", "--batch", "--export-options",
                                      "export-minimal", "--export", fingerprint])
    require(public, "Missing release public key")

    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replacing files also protects previous snapshots hard-linked into the stage.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            file.write(data)
            os.fchmod(file.fileno(), 0o644)
        os.replace(file.name, path)

    write(repo / KEY, public)
    data = serialize(rows)
    write(repo / CATALOG, data)
    write(repo / (CATALOG + ".asc"), sign(data, fingerprint))
    stamp = formatdate(usegmt=True)
    for suite, packages in prepared.items():
        base = repo / "dists" / suite
        compressed = gzip.compress(packages, compresslevel=9, mtime=0)
        aliases = base / INDEX / "by-hash/SHA256"
        if aliases.is_dir():
            for alias in aliases.iterdir():
                require(re.fullmatch("[0-9a-f]{64}", alias.name) and sha(alias.read_bytes()) == alias.name,
                        f"Unexpected by-hash file: {alias}")
                alias.unlink()
        for suffix, body in (("", packages), (".gz", compressed)):
            write(base / INDEX / ("Packages" + suffix), body)
            write(aliases / sha(body), body)
        metadata = release(suite, stamp, packages, compressed)
        write(base / "Release", metadata)
        write(base / "Release.gpg", sign(metadata, fingerprint))
        write(base / "InRelease", sign(metadata, fingerprint, inline=True))
    return verify(repo, fingerprint)
