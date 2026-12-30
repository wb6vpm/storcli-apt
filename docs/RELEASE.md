# Publish a release

## Prepare the release machine

Use clean, up-to-date checkouts in adjacent directories on a trusted amd64 machine. Work as an unprivileged maintainer with Python 3.10+, GNU binutils, dpkg-deb, Git and GnuPG 2.

| Checkout | Contents and destination |
| --- | --- |
| `wb6vpm/storcli-apt` | Publisher source, tests and reviewed catalog intended for public access. Keep binaries out of Git. The ignored `repository/` holds local staging and `dist/` holds optional local exports. |
| `wb6vpm/storcli-apt-repo` | Private deployment history. The `public/` directory contains the release browser, signed archive, public key and rendered installer. A Pages Function serves original ZIPs under `/originals/` on https://repo.storcli-apt.org. |
| `wb6vpm/storcli-apt-website` | Private guide source and release snapshot. Its own `dist/` goes to https://storcli-apt.org. |

Pass the deployment checkout root containing the tracked `.storcli-apt-repo` marker to `--restore` and `--deployment`. Keep the marker outside `public/`.

Protect the release branches. Review changes to the verifier, vendor trust anchors and catalog. Run the fixture tests on each change and confirm publication terms before public distribution.

## Create the production signing key

Do this once on the trusted Ubuntu machine you will use for releases. Work as the regular user who will run the publisher. The examples assume Bash and GnuPG 2. Install the Ubuntu packages `gnupg` and `pinentry-curses` if needed. Keep the signing key out of Git, Cloudflare, the web server and chat.

### Check for an existing key

~~~bash
umask 077
export GPG_TTY="$(tty)"
gpg --version
gpg --list-secret-keys --fingerprint 'maintainer@storcli-apt.org'
~~~

If you already have the project's signing key, skip generation. On a fresh machine, a missing key is expected. If an existing feed has been published, recover its key from the backup before continuing.

### Generate a new key for the first release

~~~bash
gpg --quick-generate-key 'StorCLI APT <maintainer@storcli-apt.org>' rsa4096 sign 2y
gpg --list-secret-keys --fingerprint 'maintainer@storcli-apt.org'
~~~

Use a strong, unique passphrase in the GnuPG prompt and store it in your password manager. Look for the `sec` entry for that email address. Copy the full 40-character primary fingerprint, with no spaces. Record the expiration date and plan a rollover well in advance. The publisher pins the exported key bytes, so even extending the key's expiration needs a coordinated release.

### Check the fingerprint and test signing

~~~bash
read -r -p 'Full primary fingerprint without spaces ' STORCLI_FINGERPRINT
export STORCLI_FINGERPRINT
export STORCLI_ORIGIN=https://repo.storcli-apt.org
(
    set -eu
    [[ "$STORCLI_FINGERPRINT" =~ ^[0-9A-F]{40}$ ]]
    gpg --list-secret-keys --fingerprint "$STORCLI_FINGERPRINT"
    work=$(mktemp -d)
    trap 'rm -f "$work/probe" "$work/probe.asc" && rmdir "$work"' EXIT
    printf '%s\n' 'StorCLI APT signing test' > "$work/probe"
    gpg --no-options --local-user "$STORCLI_FINGERPRINT" --digest-algo SHA256 \
        --armor --detach-sign "$work/probe"
    gpg --verify "$work/probe.asc" "$work/probe"
)
~~~

Check that GnuPG reports a good signature for the intended key. Nothing in this test publishes a package.

### Back up the key before you publish

Mount an encrypted removable drive. Enter its actual mount point below. The example creates a new backup directory and stops if the drive is missing or a backup with that name already exists.

~~~bash
(
    set -eu
    umask 077
    [[ "${STORCLI_FINGERPRINT:-}" =~ ^[0-9A-F]{40}$ ]]
    read -r -p 'Mounted encrypted drive path ' drive
    mountpoint -q -- "$drive"
    backup="$drive/storcli-apt-$STORCLI_FINGERPRINT"
    mkdir -m 700 -- "$backup"
    gpg --armor --output "$backup/signing-key.asc" --export-secret-keys "$STORCLI_FINGERPRINT"
    test -s "$backup/signing-key.asc"
    cp -- "$(gpgconf --list-dirs homedir)/openpgp-revocs.d/$STORCLI_FINGERPRINT.rev" "$backup/"
    test -s "$backup/$STORCLI_FINGERPRINT.rev"
    printf '%s\n' "$STORCLI_FINGERPRINT" > "$backup/fingerprint.txt"
    printf 'Backup written to %s\n' "$backup"
)
~~~

Verify you can recover the key in a separate trusted environment, then unmount the drive and keep it offline. Keep the revocation certificate private. Don't import it into your active keyring unless you intend to revoke the key. Only the primary fingerprint and public key are meant to be shared. The publisher exports the public key automatically.

See the GnuPG manual for [key generation](https://www.gnupg.org/documentation/manuals/gnupg/OpenPGP-Key-Management.html), [terminal setup](https://www.gnupg.org/documentation/manuals/gnupg/Invoking-GPG_002dAGENT.html), and [signing and backup commands](https://www.gnupg.org/documentation/manuals/gnupg/Operational-GPG-Commands.html).

## Signing subkeys and unattended releases

The private release workflow checks the Broadcom catalog and rehearses candidates in isolated Ubuntu environments. Its test key has no release authority. Production signing remains on a separate maintainer-controlled system. Do not run a general-purpose Actions runner on the signer.

The primary fingerprint stays fixed. By default the publisher explicitly signs with the primary. For automated publication set STORCLI_SIGNING_SUBKEY to the full uppercase fingerprint of a locally provisioned signing subkey. GnuPG must use that exact key. If the subkey is protected, STORCLI_PASSPHRASE_FILE can point to a private credential file on the signer. Never set this to the primary key passphrase, commit credentials, or export the primary secret to a runner. The signed result must verify under the trusted primary.

Adding a subkey changes the public certificate. First verify the binding and distribute the expanded public keyring while the old signed metadata is still valid. Update the installer digest and guide together. Existing installations must refresh /etc/apt/keyrings/storcli-archive-keyring.gpg before switching signers. Verify the primary fingerprint and the new SHA-256 independently. APT will reject a signature made with a subkey absent from its local keyring. Normal release export refuses unplanned key changes.

## Qualify a new build

Obtain the classic StorCLI ZIP directly from [Broadcom](https://www.broadcom.com/support/download-search) and keep it outside Git. Check its SHA256 against a reviewed source record in `catalog.json`. Add a record for each new upstream release. Review any upstream signing key change independently.

In a separate disposable checkout, use the publisher command below with a throwaway key and the suites under test. Repeat the [compatibility checks](COMPATIBILITY.md) against that isolated feed, including a read-only query on representative hardware. Keep the disposable key and test archive out of production.

Record the SHA-256 of the original Ubuntu `_all.deb` in `vendor_deb_sha256` and the SHA-256 of its `storcli64` executable in `executable_sha256`. The publisher prints missing digests after verifying the pinned Broadcom signature. Subsequent builds check both before repackaging. Keep the ZIP, original package, executable and rebuilt package checksums distinct.

Before publishing, check the **Broadcom** link and run the version's **Verify authenticity** commands with the downloaded files. If Broadcom changes its naming scheme, update and test the upstream link in `web/releases.js`. Keep a recoverable copy of the reviewed originals as private release assets in the deployment repository. Follow that repository's backup procedure and verify the restored ZIPs against the publisher catalog. Never stage raw vendor archives under `public/`.

Under the matching source record in `catalog.json`, add a `tested` entry keyed by the packaging revision as a string. Record the tested package SHA256 from `repository/releases.json` and list only successful suites. Review and commit catalog changes in the publisher. Export checks the exact package digest and every selected suite. If the build differs, compare tools and files and retest the resulting bytes.

## Mirror an original ZIP

The repository serves reviewed StorCLI ZIPs and the cumulative [SHA256SUMS](https://repo.storcli-apt.org/originals/SHA256SUMS) manifest under `/originals/`. A Pages Function fetches these files from the Cloudflare R2 origin at `archive.storcli-apt.org`. The private guide preview links directly to that origin so the files remain available before launch.

Keep the private backup separate and the R2 development URL disabled. Use unique filenames for new releases and preserve all existing ZIPs. Never put staging files, credentials, signing keys or revocation certificates in this bucket.

1. Verify the original against the reviewed source digest, signing key and package signature as described above. Confirm the independent private backup is recoverable.
2. Upload the unchanged ZIP to the bucket root, keeping its Broadcom filename. Fetch it back via HTTPS and compare its SHA-256 with the publisher catalog. Update the cumulative checksum file only after that succeeds.
3. Confirm the Pages Function serves the new filename and updated manifest under `https://repo.storcli-apt.org/originals/`. Compare the downloaded ZIP against the catalog. Add the verified phase to the mirror list in `web/releases.js` and update `tests/releases.js`. Check that **Download original ZIP** and **Broadcom** serve identical bytes. If a new ZIP is not mirrored yet, keep the direct vendor link available.
4. Regenerate both the repository page and website snapshot. The APT pool, indexes and installer continue to use the repository host.

## Restore the previous release

Start in `storcli-apt`. Set these values in the same shell for both the first release and subsequent updates. Use the full primary fingerprint without spaces.

~~~bash
set -e
read -r -p 'Full APT signing fingerprint ' STORCLI_FINGERPRINT
STORCLI_ORIGIN=https://repo.storcli-apt.org
export STORCLI_FINGERPRINT STORCLI_ORIGIN
git status --short
git -C ../storcli-apt-repo status --short
~~~

For the first release, start with no `repository/` directory and skip the restore command. For an existing feed, restore the last signed archive from the private deployment checkout before adding packages to a fresh publisher checkout.

~~~bash
python3 scripts/export.py --restore ../storcli-apt-repo
~~~

Restore never overwrites existing staging. If `repository/` already exists, confirm it is current before continuing. If unsure, keep it intact and restore in a fresh checkout.

## Stage and export

Unlock the production signing key locally if necessary. For the first production release of P37 through P40, use revision 2. The previous private builds had a placeholder maintainer address. Run the command below once per ZIP, with all five tested suites.

~~~bash
read -r -p 'Absolute path of reviewed vendor ZIP ' input_zip
python3 scripts/publish.py "$input_zip" --fingerprint "$STORCLI_FINGERPRINT" --revision 2 --suites bionic focal jammy noble resolute
~~~

For future releases, include only the suites that qualify. A new upstream version defaults to revision 1. For packaging changes or newly qualified suites, increment `--revision` and list every intended suite for that revision. Published versions are immutable.

The publisher verifies the ZIP digest, pinned vendor key, detached signature, package identity and executable requirements. It repackages only the signed program, omitting vendor control scripts and the malformed `Provides` field. It checks the resulting package, key, catalog, indices and signatures before replacing local staging.

Export the complete verified snapshot to the private checkout. Export preserves previous release records and leaves all Git operations to the maintainer. For a local inspection copy only, `python3 scripts/export.py` writes to the publisher's `dist/`.

~~~bash
python3 scripts/export.py --deployment ../storcli-apt-repo
git -C ../storcli-apt-repo add -A -- public/
git -C ../storcli-apt-repo diff --cached --stat
git -C ../storcli-apt-repo ls-files 'public/dists/*/Release.gpg'
~~~

Check all five detached signatures, inline signatures, public key, package pool, indices, catalog and installer. Review the staged files for unexpected content before committing. Never stage the publisher's `repository/`, test output, vendor ZIPs or signing secrets.

## Deploy the package host

When ready to serve the files publicly, connect a dedicated Cloudflare Pages project to the private `storcli-apt-repo` repository. Set the production branch to `main` and the output directory to `public`. Leave the build command empty and turn off preview deployments. A private Git repository does not make deployed files private.

After review, commit the staged deployment in `storcli-apt-repo` and push it separately through the protected branch. Serve the snapshot at the root of the APT origin. Preserve exact bytes, keep APT paths free of redirects and HTML challenges, revalidate release metadata and cache immutable pool files. A client mid-deploy may need to repeat `apt update` if a previous by-hash URL disappears.

Check the signing fingerprint and key digest through an independent channel. Test the HTTPS installation on a clean Ubuntu client. On an existing test client, run `apt update`, `apt-cache policy storcli` and `apt-cache madison storcli`. Verify the installed program version and a subsequent upgrade before promoting the guide.

## Check the release browser and standalone downloads

The package host serves the release browser at `/`. Export copies the reviewed templates in `web/` and builds `catalog.js` from the verified signed rows and the corresponding Broadcom package digests in `catalog.json`. A tested build stays off the public page until it appears in the signed feed. The HTML, scripts and styles are hosting files. The detached signature on `releases.json` covers the archive catalog, not the page assets.

Check the homepage on the repository host and filter by Ubuntu release. Confirm every exact link and download hash against the matching suite index. Check the original Broadcom digest separately. Follow a package back to the guide after refreshing its snapshot and confirm the selected OS and version.

Each export derives `public/_redirects` from signed releases and verifies it before a guide import or restore. Each eligible suite gets a rolling `/downloads/SUITE/latest/` and fixed `/downloads/SUITE/VERSION/` path, with and without a trailing slash. Both redirect directly to a package under `/pool/`. Use the exact version on the release page so the checksum continues to match after a new release.

Check a rolling path and an exact path with `curl -sSIL`. Verify the target filename, attachment header and downloaded SHA-256 against the matching signed release entry. Unsupported combinations must return 404. Cloudflare Pages accepts 2,000 static rules. Export stops at the limit rather than dropping entries.

## Refresh the guide

From `storcli-apt`, use the same shell, reviewed publisher revision and deployed `public/` snapshot. The website importer runs the trusted publisher verifier. It compares the deployed homepage assets and catalog with the reviewed export, and checks that both installers are byte-identical.

~~~bash
cd ../storcli-apt-website
python3 scripts/sync.py ../storcli-apt --deployment ../storcli-apt-repo \
    --fingerprint "$STORCLI_FINGERPRINT" --origin "$STORCLI_ORIGIN"
python3 scripts/build.py
cmp dist/install.sh ../storcli-apt-repo/public/install.sh
python3 -m unittest discover -s tests -v
git status --short
~~~

Review the source ZIP and installer version picker, then commit and push the website snapshot separately. Verify the hosted installer matches the digest shown on the guide. If the installer changes, update the guide immediately after the package host. Stale commands fail verification until users reload. Package-only updates leave the installer unchanged.

## Recovery

Keep the last good deployment available. After an interrupted staging swap, restore from the last good private deployment in a fresh checkout. Rolling back a host leaves installed clients unchanged. For a bad release, stop rollout, publish a corrected higher revision and issue explicit downgrade or hold instructions as needed. Monitor key expiry and endpoint freshness. Emergency withdrawals and key rotation are manual. APT Release files have a date and no `Valid-Until` deadline.
