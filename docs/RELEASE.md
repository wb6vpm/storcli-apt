# Publish a release

## Prepare once

Use a clean, trusted checkout on a dedicated amd64 machine with Python 3.10+, GNU binutils, dpkg-deb, Git and GnuPG 2. Work as an unprivileged maintainer. Keep the private signing key and backups outside the checkout and hosting environment. Use a dedicated passphrase-protected APT signing identity compatible with all supported clients. For example, create one interactively with gpg --full-generate-key and choose an RSA signing key of at least 3072 bits. Verify the full primary fingerprint independently. Plan renewal before expiry. The publisher deliberately rejects silent key replacement.

The installation guide is planned for https://storcli-apt.org. The APT origin and installer use https://repo.storcli-apt.org. The publisher has no remote credentials. Protect the release branch and review changes to the verifier, vendor trust anchors and catalog. Run the fixture tests on every change. Before public distribution, confirm the publication terms and the actual program on hardware. Test on an isolated host first.

## Qualify a new build

In a separate disposable checkout, stage a candidate with a throwaway signing key and only the suites to test. The catalog source SHA256 identifies the vendor ZIP. Use a local, isolated feed for testing. Never copy the disposable key or its signed repository into production. Repeat the checks in [COMPATIBILITY.md](COMPATIBILITY.md) with the actual program. Under the matching source record in `catalog.json`, add a `tested` entry keyed by the numeric revision as a string. Its `sha256` is the tested .deb digest from `repository/releases.json`, and its `suites` list contains only successful Ubuntu targets. A source digest alone never enables a package.

The export checks the exact package digest and each requested suite. If the production build differs from the tested package, compare the build tools and files, then retest the resulting bytes. Never change the recorded hash just to pass the check. A published version is immutable.

## Build on the release machine

1. Obtain the classic StorCLI ZIP directly from [Broadcom](https://www.broadcom.com/support/download-search). Keep it outside Git. Check its SHA256 against a reviewed source record. The input catalog is separate from the list of packages you have published. Add one row for any new release. Require independent review for any upstream signing key change.
2. Start from the latest signed repository tree. For a first release the repository/ directory should be absent. Check that no uncommitted changes would be lost. Test each intended suite and confirm the native executable works on representative hardware. Select only suites that passed. The following example stages one release for Jammy.
3. Supply the full primary fingerprint, without spaces. Unlock the signing key locally if required.

~~~bash
set -e
read -r -p 'Full APT signing fingerprint ' STORCLI_FINGERPRINT
STORCLI_ORIGIN=https://repo.storcli-apt.org
export STORCLI_FINGERPRINT STORCLI_ORIGIN
read -r -p 'Absolute path of reviewed vendor ZIP ' input_zip
python3 scripts/publish.py "$input_zip" --fingerprint "$STORCLI_FINGERPRINT" --suites jammy
python3 scripts/export.py
git add -- repository/ catalog.json
git diff --cached --stat
git ls-files 'repository/dists/*/Release.gpg'
~~~

Confirm all five detached signatures are staged alongside the inline signatures, public key, package pool, indices and release catalog. Verify a clean checkout before hosting.

For an approved five-suite release use --suites bionic focal jammy noble resolute. Repeat the publisher for additional ZIPs. The first packaging revision is 1. If the packaging needs a change or a new suite qualifies later, increment --revision and list all intended suites for the new revision. Old versions remain available. Never reuse a published version. If the process is interrupted during the directory swap, restore the previously committed tree in a clean checkout before trying again.

The publisher verifies the ZIP hash, pinned key, detached vendor signature, package version, architecture, executable format, loader and library requirements. It copies just the signed program into a clean amd64 package. It omits vendor control scripts and the malformed Provides field. It reads back the package and verifies both APT signatures, indices, hashes, key identity and release list in a staging directory before replacing repository/.

## Deploy after review

The package server needs the contents of dist/ at the root of one HTTPS hostname. Deploy all files as one snapshot. Preserve exact response bytes. Avoid redirects to HTML and challenge pages. Use no-cache revalidation for release metadata and immutable caching for the pool. Keep a previous release available for recovery. An unlucky client mid-deploy may need to repeat apt update if its old by-hash URL is no longer served.

For future Cloudflare Pages Git integration use a dedicated project connected to the package repository. The build command is python3 scripts/export.py, output directory dist, production branch main. Set STORCLI_FINGERPRINT to the independently verified public fingerprint and STORCLI_ORIGIN to the production HTTPS origin. Both values are public. The build environment needs Python, GnuPG and dpkg-deb. If the builder lacks them, run export on a trusted Linux runner and use a Pages direct upload of dist/ instead. The hosting service never needs signing secrets. Keep automatic previews disabled or private until launch. Never upload build/, the vendor ZIP, a home directory or a signing key.

Once the package host and protected branch are ready, approve the staged package diff, commit it and push through the reviewed branch. Check the HTTPS endpoint from a clean client before updating the separate website snapshot. Check the release fingerprint and key digest over an independent channel. On an existing test client run apt update, apt-cache policy storcli and apt-cache madison storcli. Install, verify the program version and test a subsequent update. APT receives newly published versions independently of changes to the documentation site.

## Installer integrity

The export step generates install.sh from scripts/install.sh, the package origin and the public key SHA256. The website importer consumes the same template from the reviewed checkout. Use the same STORCLI_ORIGIN for both. Require byte equality with cmp dist/install.sh ../storcli-apt-website/dist/install.sh before deployment. Confirm the file at the HTTPS endpoint has the displayed digest after deploying. If the script changes, publish the website update immediately afterward. Stale commands fail verification until users reload the guide. Package-only updates do not change the script.

## Recovery

If publication fails, leave the last good snapshot in place and fix the build. A host rollback does not downgrade installed clients. For a bad release, stop rollout, publish a corrected higher revision, and issue explicit downgrade or hold instructions as needed. This initial publisher does not automate emergency withdrawals or key rotation. Periodically monitor key expiry and endpoint freshness. APT Release files have a Date and no Valid-Until deadline.
