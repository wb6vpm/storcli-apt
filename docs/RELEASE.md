# Publish a release

## Prepare the release machine

Use clean, up-to-date checkouts in adjacent directories on a trusted amd64 machine. Work as an unprivileged maintainer with Python 3.10+, GNU binutils, dpkg-deb, Git and GnuPG 2.

| Checkout | Contents and destination |
| --- | --- |
| `wb6vpm/storcli-apt` | Publisher source, tests and reviewed catalog intended for public access. Keep binaries out of Git. The ignored `repository/` holds local staging and `dist/` holds optional local exports. |
| `wb6vpm/storcli-apt-repo` | Private deployment history. Only `public/` goes to https://repo.storcli-apt.org, including the release browser, signed archive, public key and rendered installer. |
| `wb6vpm/storcli-apt-website` | Private guide source and release snapshot. Its own `dist/` goes to https://storcli-apt.org. |

Pass the deployment checkout root containing the tracked `.storcli-apt-repo` marker to `--restore` and `--deployment`. Keep the marker outside `public/`.

Keep the private signing key and backups outside all three checkouts and hosting environments. For example, run `gpg --full-generate-key` to create a dedicated passphrase-protected RSA signing key of at least 3072 bits. Verify the full primary fingerprint independently. Plan renewal before expiry. The publisher rejects silent key replacement.

Protect the release branches. Review changes to the verifier, vendor trust anchors and catalog. Run the fixture tests on each change and confirm publication terms before public distribution.

## Qualify a new build

Obtain the classic StorCLI ZIP directly from [Broadcom](https://www.broadcom.com/support/download-search) and keep it outside Git. Check its SHA256 against a reviewed source record in `catalog.json`. Add a record for each new upstream release. Review any upstream signing key change independently.

In a separate disposable checkout, use the publisher command below with a throwaway key and the suites under test. Repeat the [compatibility checks](COMPATIBILITY.md) against that isolated feed, including a read-only query on representative hardware. Keep the disposable key and test archive out of production.

Record the SHA-256 of the original Ubuntu `_all.deb` in `vendor_deb_sha256`. On first inspection of a new upstream ZIP, the publisher prints this digest after verifying the pinned Broadcom signature. Subsequent builds check it before repackaging. The ZIP digest, original package digest and each rebuilt package digest cover different bytes.

Under the matching source record in `catalog.json`, add a `tested` entry keyed by the packaging revision as a string. Record the tested package SHA256 from `repository/releases.json` and list only successful suites. Review and commit catalog changes in the publisher. Export checks the exact package digest and every selected suite. If the build differs, compare tools and files and retest the resulting bytes.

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

Unlock the production signing key locally if necessary. This example stages one approved build for Jammy.

~~~bash
read -r -p 'Absolute path of reviewed vendor ZIP ' input_zip
python3 scripts/publish.py "$input_zip" --fingerprint "$STORCLI_FINGERPRINT" --suites jammy
~~~

Use `--suites bionic focal jammy noble resolute` only when all five qualify. Repeat for each ZIP. The first revision defaults to 1. For packaging changes or newly qualified suites, increment `--revision` and list every intended suite for that revision. Published versions are immutable.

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
