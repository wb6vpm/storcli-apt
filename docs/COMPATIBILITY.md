# Compatibility and test scope

Classic StorCLI 007.x, Ubuntu amd64, component main. The installer selects by OS codename. Package eligibility is per release and suite. Never use a different suite to bypass an unavailable version.

| Ubuntu LTS | Suite | Tested APT version | Synthetic package lifecycle |
| --- | --- | --- | --- |
| 18.04 | bionic | 1.6.12ubuntu0.1 | Passed |
| 20.04 | focal | 2.0.9 | Passed |
| 22.04 | jammy | 2.4.13 | Passed |
| 24.04 | noble | 2.8.3 | Passed |
| 26.04 | resolute | 3.2.0 | Passed |

Each native Ubuntu userspace installed the first signed test package, saw both versions after an index refresh, upgraded, downgraded, held and released the package. The tests also checked the program path, permissions, key digest, corrupted index and corrupted package. A separate localhost HTTP run verified key download, by-hash requests and the two-release upgrade. No hardware, firmware, vendor program or public endpoint was used. Test signatures here used disposable GnuPG 1 keys because the isolated runner blocked GnuPG 2 agent startup. Verification used current GnuPG and each suite's APT. The included workflow targets GnuPG 2 for both signing and verification.

Before approving any real build, repeat those tests on each target, execute the real CLI version query and a read-only controller query, and verify the output against representative hardware. The ELF check only screens out known incompatibilities. Check CPU and library requirements, existing packages, local scripts, firmware and support coverage separately. The oldest two Ubuntu releases require special attention to security maintenance.

Ubuntu 28.04 is reserved for later testing. Add its confirmed suite, ABI baseline, CI image and website entry only after testing an actual release. StorCLI2 and other CPU architectures are outside this build.
