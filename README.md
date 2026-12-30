# storcli-apt

A maintainer builds each classic StorCLI 007.x package once and publishes it to a signed APT repository. Each Ubuntu suite lists only the versions approved for that release. Installation uses the server's existing APT client and adds the executable and a symlink. There is no new service, download hook or local package builder.

**Publisher 0.7.0** | [Installation guide](https://storcli-apt.org/) | [Releases](https://repo.storcli-apt.org/)

The initial signed release contains P37 through P40 for Ubuntu 18.04, 20.04, 22.04, 24.04 and 26.04 on amd64. See the [test matrix](docs/COMPATIBILITY.md) for the scope of testing. Check Broadcom's release notes for your controller and firmware.

The StorCLI APT signing key is `StorCLI APT <maintainer@storcli-apt.org>`. Check its full fingerprint before trusting the repository.

```text
30EC 49B5 C4DC 5D71 D2C4  21CC 3845 E5C2 79E4 00AB
```

The [public key](https://repo.storcli-apt.org/storcli-archive-keyring.gpg) has SHA-256 `d2cee740c5bf4f769f1aee389a2297deea9fb6ef7535c3b302ae201681447505`.

The dedicated release signing subkey is `E193C7192875718F3830F1254DBAB7E3E0DB63F0`. Its binding expires on December 30, 2027. The primary fingerprint above is unchanged.

### One-time keyring update

If you installed with the original primary-only keyring, update it before the next subkey-signed release. New installations already include the subkey. This Bash command accepts only the original or the current keyring, keeps package holds in place and refreshes just this repository. Verify the expected fingerprints and digest independently first.

~~~bash
(
  set -euo pipefail
  key=/etc/apt/keyrings/storcli-archive-keyring.gpg
  [[ -f "$key" && ! -L "$key" ]] || { echo "Existing StorCLI keyring not found"; exit 1; }
  old=888e861aa4213c348dc79611cd673d683dcac03e327875b4c2025f51755e9fb1
  new=d2cee740c5bf4f769f1aee389a2297deea9fb6ef7535c3b302ae201681447505
  have=$(sha256sum "$key" | cut -d' ' -f1)
  if [[ "$have" == "$new" ]]; then echo "Keyring already current"; exit 0; fi
  [[ "$have" == "$old" ]] || { echo "Unexpected keyring. Stopping."; exit 1; }
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  /usr/lib/apt/apt-helper download-file https://repo.storcli-apt.org/storcli-archive-keyring.gpg "$work/key.gpg" "SHA256:$new"
  temp=$(sudo mktemp "$key.XXXXXX")
  sudo install -o root -g root -m 0644 "$work/key.gpg" "$temp"
  printf '%s  %s\n' "$new" "$temp" | sha256sum -c -
  sudo mv -T "$temp" "$key"
  sudo apt-get -o Dir::Etc::sourcelist=/etc/apt/sources.list.d/storcli.list -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=false -o APT::Update::Error-Mode=any update
)
~~~

## Contact

- For installation help, email [support@storcli-apt.org](mailto:support@storcli-apt.org). Include the Ubuntu release, StorCLI version and error message.
- For packaging and repository questions, email [maintainer@storcli-apt.org](mailto:maintainer@storcli-apt.org).
- Report vulnerabilities privately to [security@storcli-apt.org](mailto:security@storcli-apt.org). See [SECURITY.md](SECURITY.md) before sharing logs.

## No warranty

To the extent permitted by law, the maintainers provide StorCLI APT, including its repository, packages, installer and documentation, "as is" without any express or implied warranty. This includes warranties of merchantability, fitness for a particular purpose and noninfringement.

We cannot guarantee compatibility with your controller or firmware, uninterrupted service or protection against data loss. Check your backups and test changes before using them on a production system.

Broadcom's license and any warranties it provides for StorCLI are separate. This notice does not limit any rights that cannot be waived under applicable law.

## One-command installation

The [installer source](scripts/install.sh) is the Bash template. The website renders the install command, serves the complete rendered script for inspection and shows its digest. The package host independently renders the identical file. The install command downloads a temporary file with Ubuntu's apt-helper, checks its SHA256 and runs it with Bash. No Git checkout, curl or permanent client helper is needed.

The script in this source tree has unfilled placeholders and stops before making changes. Only the verified production export can be installed. The following examples show the flags for a downloaded and verified release script.

~~~sh
bash install.sh --latest
bash install.sh --latest --hold
bash install.sh --version 007.3603.0000.0000-2 --hold
bash install.sh --suite jammy --latest
~~~

Omit the suite to auto-detect Ubuntu. An explicit suite must match the server. Select one version at a time. An exact version remains eligible for future upgrades unless held. The installer applies a requested hold after confirming the installed version. Remove an existing hold before asking for another version. Choosing an older version explicitly can downgrade the package. The installer checks existing key and source files before changing them. It refreshes only this feed and scopes installation to it. If a dependency is missing, install it from Ubuntu first.

[Browse issues](https://github.com/wb6vpm/storcli-apt/issues) or [open a report](https://github.com/wb6vpm/storcli-apt/issues/new). Remove device serial numbers, private hostnames and credentials from logs.

## Standalone downloads

Browse [StorCLI releases](https://repo.storcli-apt.org/) on the package server. Choose your Ubuntu release and use **Download .deb** to fetch a specific build. This leaves APT sources unchanged. For scripted downloads, use the suite codename and either the full version or `latest`. For example, the Jammy paths are `/downloads/jammy/007.3909.0000-2/` and `/downloads/jammy/latest/` on the APT host. Follow the HTTP redirect to the immutable filename. Publishing updates the release list and the latest target together. To install through APT, follow the link beside a version to open the guide with that package and Ubuntu release selected.

Compare the downloaded file with the **Download SHA-256** for that version. The **Broadcom SHA-256** covers the original, signature-verified Ubuntu `_all.deb` in the vendor ZIP. The project rebuilds package metadata and adds a symlink, so the two files have different digests.

Choose **Download original ZIP** for the unmodified file from the package server or **Broadcom** for the same file from the vendor. The package server also provides [ZIP checksums](https://repo.storcli-apt.org/originals/SHA256SUMS). For example, the original P40 file is at [STORCLI_SAS3.5_P40.zip](https://repo.storcli-apt.org/originals/STORCLI_SAS3.5_P40.zip).

Expand **Verify authenticity** to see all four SHA-256 values and the exact Bash commands for that version. They verify the original ZIP, the original signed Ubuntu package, the rebuilt download and the executable shared by both packages. The commands pin the public key and signer and compare both copies of `storcli64` without running them. Broadcom's signature covers the original Ubuntu package only. Our project calculates these hashes. Verify the vendor signing fingerprint independently when establishing trust.

## On a client

After adding the signed source from the installation guide, use normal APT commands.

~~~sh
sudo apt update
apt-cache policy storcli
apt-cache madison storcli
sudo apt install storcli
~~~

For system upgrades use sudo apt upgrade. To update just this package use sudo apt install --only-upgrade storcli. For an exact version, copy a full version string including its packaging revision from madison.

~~~sh
read -r -p 'Version from madison ' version
sudo apt install "storcli=$version"
sudo apt-mark hold storcli
~~~

Run sudo apt-mark unhold storcli to accept upgrades again. Review any downgrade before confirming. Check existing manual installations and conflicting packages first. The binary is installed root-owned at /opt/MegaRAID/storcli/storcli64 with mode 0755 and linked as /usr/bin/storcli64. This package makes no controller or Plex Bays configuration changes.

## On the publishing machine

Use [the release procedure](docs/RELEASE.md) and [the testing matrix](docs/COMPATIBILITY.md). This repository holds the publisher source, tests and qualification records. Keep binaries out of its Git history. The publisher stages signed packages and suite indices locally in the ignored `repository/` directory. The ignored `dist/` directory is for optional local exports.

The private `storcli-apt-repo` checkout holds the complete package deployment under `public/`. The separate private `storcli-apt-website` checkout builds the guide from the publisher source and verified deployment metadata. Existing clients can get new releases through APT as soon as the package host updates.

## Reproduce the tests

Use a disposable, clean checkout on Ubuntu 24.04 amd64 with Python 3, GCC, libc6-dev, binutils, dpkg, GnuPG 2 and Docker. No production keys or vendor archives are required.

~~~sh
python3 -m unittest discover -s tests -v
python3 tests/fixtures.py
for suite in bionic focal jammy noble resolute; do
    docker run --rm --network none -e STORCLI_FIXTURE_CONTAINER=yes \
        -v "$PWD/tests:/mnt/tests:ro" -v "$PWD/build:/mnt/build:ro" \
        "ubuntu:$suite" bash /mnt/tests/apt.sh "$suite" || break
done
~~~

The container test replaces APT sources inside its disposable root. Never run tests/apt.sh on a server. The test packages contain an inert executable and have short-lived signatures. Keep build/ private and separate from repository/. Only the signed production export belongs on a package server.
