# Compatibility and test scope

Classic StorCLI 007.x, Ubuntu amd64, component main. The installer selects by OS codename. Package eligibility is per release and suite. Never use a different suite to bypass an unavailable version.

## Real package tests on December 30, 2026

We checked the SHA256 digest of each Broadcom ZIP and verified the detached signature of the Ubuntu package against the pinned vendor key. We then rebuilt each amd64 package and tested it with a disposable APT signing key. Revision 2 sets the package maintainer to `StorCLI APT <maintainer@storcli-apt.org>`. It replaces the private revision 1 candidates. We verified that the executable in every new build is byte-identical to the corresponding original and previous build. Each cell records a clean installation, installed maintainer check, executable SHA256 comparison with the vendor payload, symlink and mode check, an unprivileged `storcli64 -v` returning the expected version, and package removal.

| Package | 18.04.5 | 20.04.5 | 22.04.5 | 24.04.4 | 26.04.1 |
| --- | --- | --- | --- | --- | --- |
| P40 `007.3909.0000-2` | Pass | Pass | Pass | Pass | Pass |
| P39 `007.3811.0000-2` | Pass | Pass | Pass | Pass | Pass |
| P38 `007.3703.0000.0000-2` | Pass | Pass | Pass | Pass | Pass |
| P37 `007.3603.0000.0000-2` | Pass | Pass | Pass | Pass | Pass |

All five Ubuntu Base environments rejected an incorrect suite and an absent version. Each listed all four packages, selected P40 as latest, rolled back to P37, kept P37 while held, rejected an attempt to overwrite that hold and upgraded to P40 after release. APT logged a harmless ownership warning for its terminal log in the isolated user namespace. The package database audit passed.

We also checked the production-signed release using the original public key and an isolated HTTPS server. All five Ubuntu environments accepted the signed indexes and selected P40. All 20 exact-version installs passed. We verified package hashes, downgrade, hold, release and upgrade behavior. The same indexes were rejected when APT received an unrelated key.

The tests used Ubuntu userspaces on a shared kernel. They cover software installation and package management. The isolated HTTPS tests do not exercise public DNS or Cloudflare. We have not tested a physical RAID controller or firmware in these environments. Check the controller and firmware support in Broadcom's release notes.

In `catalog.json`, each source ZIP may have a `tested` map keyed by packaging revision. Record the tested .deb SHA256 and only the suites that passed. A new version, changed binary, or new revision has no implicit eligibility. The live guide uses the subset included in the signed release.

## Synthetic regression tests

| Ubuntu LTS | Suite | Tested APT version | Synthetic package lifecycle |
| --- | --- | --- | --- |
| 18.04 | bionic | 1.6.12ubuntu0.1 | Passed |
| 20.04 | focal | 2.0.9 | Passed |
| 22.04 | jammy | 2.4.13 | Passed |
| 24.04 | noble | 2.8.3 | Passed |
| 26.04 | resolute | 3.2.0 | Passed |

Each native Ubuntu userspace installed the first signed test package, saw both versions after an index refresh, upgraded, downgraded, held and released the package. The tests also checked the program path, permissions, key digest, corrupted index and corrupted package. A separate localhost HTTP run verified key download, by-hash requests and the two-release upgrade. Those fixture runs used no vendor binary or public endpoint. Test signatures here used disposable GnuPG 1 keys because the isolated runner blocked GnuPG 2 agent startup. Verification used current GnuPG and each suite's APT. The included workflow targets GnuPG 2 for both signing and verification.

Before approving any real build, repeat those tests on each target, execute the real CLI version query and a read-only controller query, and verify the output against representative hardware. The ELF check only screens out known incompatibilities. Check CPU and library requirements, existing packages, local scripts, firmware and support coverage separately. The oldest two Ubuntu releases require special attention to security maintenance.

Ubuntu 28.04 is reserved for later testing. Add its confirmed suite, ABI baseline, CI image and website entry only after testing an actual release. StorCLI2 and other CPU architectures are outside this build.
