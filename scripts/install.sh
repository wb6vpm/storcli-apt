#!/bin/bash
# StorCLI APT bootstrap. Generated from scripts/install.sh by the publisher.
# StorCLI APT is provided "as is" without warranty to the extent permitted by law.
# Check your backups before use. See the project README for the full notice.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 022
origin='@ORIGIN@'
key_sha256='@KEY_SHA256@'
key=storcli-archive-keyring.gpg
keypath=/etc/apt/keyrings/$key
list=/etc/apt/sources.list.d/storcli.list
args=("$@")

die() { printf 'StorCLI: %s\n' "$*" >&2; exit 1; }
help_text() {
    echo 'Usage: bash install.sh [--latest | --version VERSION] [--hold] [--suite CODENAME]'
    echo 'Ubuntu amd64 only. Default: newest published version for this Ubuntu release.'
    echo 'Use the full APT version including the revision. Existing holds are respected.'
}

selection='' expected='' hold=no
while (($#)); do
    case $1 in
        --help|-h) help_text; exit 0 ;;
        --hold) hold=yes ;;
        --latest|--version|--version=*)
            [[ -z $selection ]] || die 'Select a single version or --latest.'
            case $1 in
                --latest) selection=latest ;;
                --version) (($# > 1)) || die 'Missing version.'; selection=$2 ;;
                *) selection=${1#*=} ;;
            esac
            [[ $1 == --latest || $selection =~ ^007\.[0-9]{4}\.[0-9]{4}(\.[0-9]{4})?-[1-9][0-9]*$ ]] ||
                die 'Use an exact APT version including its revision.'
            if [[ $1 == --version ]]; then shift; fi
            ;;
        --suite)
            (($# > 1)) && [[ -z $expected && -n $2 ]] || die 'Supply one Ubuntu codename.'
            expected=$2; shift ;;
        *) die "Unknown argument $1. See --help." ;;
    esac
    shift
done
selection=${selection:-latest}
[[ $key_sha256 =~ ^[0-9a-f]{64}$ ]] || die 'Preview only. No production key is configured.'
[[ -f /etc/os-release ]] || die 'Cannot detect Ubuntu.'
. /etc/os-release
case "${ID:-}:${VERSION_ID:-}:$(dpkg --print-architecture)" in
    ubuntu:18.04:amd64) suite=bionic ;;
    ubuntu:20.04:amd64) suite=focal ;;
    ubuntu:22.04:amd64) suite=jammy ;;
    ubuntu:24.04:amd64) suite=noble ;;
    ubuntu:26.04:amd64) suite=resolute ;;
    *) die 'Requires Ubuntu 18.04, 20.04, 22.04, 24.04 or 26.04 on amd64.' ;;
esac
[[ -z $expected || $expected == "$suite" ]] || die "Requested $expected, detected $suite."
[[ ${VERSION_CODENAME:-$suite} == "$suite" ]] || die 'Ubuntu version and codename disagree.'
if (( EUID )); then
    command -v sudo >/dev/null || die 'Run the verified script as root or install sudo.'
    exec sudo -- /bin/bash "$0" "${args[@]}"
fi

echo "Ubuntu $VERSION_ID ($suite), amd64. Checking the StorCLI repository."
work=$(mktemp -d /tmp/storcli.XXXXXXXX)
added_key=no added_list=no keep=no
cleanup() {
    if [[ $keep == no ]]; then
        if [[ $added_list == yes ]]; then rm -f "$list"; fi
        if [[ $added_key == yes ]]; then rm -f "$keypath"; fi
    fi
    rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
chmod 0755 "$work"
cd "$work"
printf 'deb [arch=amd64 signed-by=%s] %s %s main\n' "$keypath" "$origin" "$suite" >source.list
for path in "$list" "$keypath"; do
    [[ ! -L $path && ( ! -e $path || -f $path ) ]] || die "Unexpected file at $path."
done
if [[ -e $list ]]; then
    cmp -s source.list "$list" || die "Existing $list differs. Review it before continuing."
fi
if [[ -e $keypath ]]; then
    printf '%s  %s\n' "$key_sha256" "$keypath" | sha256sum -c - ||
        die 'Existing repository key differs. Check the published fingerprint.'
else
    /usr/lib/apt/apt-helper download-file "$origin/$key" "$work/key.gpg" "SHA256:$key_sha256"
    mkdir -p /etc/apt/keyrings
    install -m 0644 key.gpg "$keypath"
    added_key=yes
fi
if [[ ! -e $list ]]; then
    install -m 0644 source.list "$list"
    added_list=yes
fi

# Refresh only this source, preserving all other package lists. Reject stale cached results.
scope=(-o "Dir::Etc::sourcelist=$list" -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=false)
apt-get "${scope[@]}" -o APT::Update::Error-Mode=any update 2>&1 | tee update.log
if grep -Eq '^(Err:|W: Failed to fetch|W: Some index files failed)' update.log; then
    die 'The signed package index did not refresh.'
fi
apt-cache "${scope[@]}" madison storcli | awk -F ' *\\| *' '$1 ~ /storcli$/ {print $2}' >versions
target=''
while read -r v; do
    [[ $v =~ ^007\.[0-9]{4}\.[0-9]{4}(\.[0-9]{4})?-[1-9][0-9]*$ ]] || continue
    if [[ $selection == "$v" ]]; then target=$v; break; fi
    if [[ $selection == latest ]] && { [[ ! $target ]] || dpkg --compare-versions "$v" gt "$target"; }; then
        target=$v
    fi
done <versions
[[ $target ]] || die "No matching release for $suite ($selection). Check the listed versions."
current=''
if [[ $(dpkg-query -W -f='${db:Status-Status}' storcli 2>/dev/null || true) == installed ]]; then
    current=$(dpkg-query -W -f='${Version}' storcli)
fi
holds=$(apt-mark showhold)
if [[ $current != "$target" ]]; then
    if grep -Fxq storcli <<<"$holds"; then
        die 'A different version is held. Review it and run sudo apt-mark unhold storcli to change versions.'
    fi
    if [[ $selection == latest && -n $current ]] && dpkg --compare-versions "$current" gt "$target"; then
        die 'Installed version is newer than the repository. Choose an explicit version to downgrade.'
    fi
    # Keep other archives, including any package of the same name, out of this install.
    apt-get "${scope[@]}" --no-remove install "storcli=$target"
else
    echo "storcli $target is already installed."
fi
[[ $(dpkg-query -W -f='${db:Status-Status} ${Version}' storcli) == "installed $target" ]] ||
    die 'Installation could not be confirmed. No hold was applied.'
keep=yes
if [[ $hold == yes ]]; then
    apt-mark hold storcli
    apt-mark showhold | grep -Fx storcli >/dev/null || die 'Could not confirm the hold.'
fi
echo "Installed storcli $target on $suite."
if apt-mark showhold | grep -Fx storcli >/dev/null; then
    echo 'Held. To resume upgrades, run sudo apt-mark unhold storcli.'
fi
