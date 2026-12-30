#!/bin/bash
# Input paths are always sandbox-internal. All writes are confined to disposable roots.
set -euo pipefail
if [[ ! -f /.dockerenv || "${STORCLI_FIXTURE_CONTAINER:-}" != yes ]]; then
    echo "Use only the disposable Docker environment in the test workflow." >&2
    exit 2
fi
trap 'echo "Failure at line $LINENO: $BASH_COMMAND" >&2' ERR
. /etc/os-release
suite="$1"
test "${VERSION_CODENAME:-$UBUNTU_CODENAME}" = "$suite"
test -d /mnt
test "$(id -u)" -eq 0
echo "Testing $PRETTY_NAME / $(apt --version) / $suite"
old=007.3603.0000.0000-1
new=007.3909.0000-1
src=/tmp/public
first="${2:-/mnt/build/first/repository}"
second="${3:-/mnt/build/second/repository}"
test -f "$first/dists/$suite/InRelease" && test -f "$second/dists/$suite/InRelease"
key=storcli-archive-keyring.gpg
cmp "$first/$key" "$second/$key"
# Use the isolated container's fixture source exclusively.
rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*.sources /etc/apt/sources.list.d/*.list
mkdir -p /etc/apt/keyrings
digest=$(sha256sum "$first/$key" | cut -d " " -f1)
echo 'Verify key bootstrap with apt-helper'
/usr/lib/apt/apt-helper download-file "file:$first/$key" /tmp/testkey "SHA256:$digest"
cmp "/tmp/testkey" "$first/$key"
if /usr/lib/apt/apt-helper download-file "file:$first/$key" /tmp/testkey-tampered "SHA256:$(printf '%064d' 0)" >/tmp/check-key.log 2>&1; then
    echo 'Incorrect key digest was accepted.' >&2; exit 1
fi
cat /tmp/check-key.log
install -m 0644 /tmp/testkey "/etc/apt/keyrings/$key"
printf 'deb [arch=amd64 signed-by=/etc/apt/keyrings/%s] file:%s %s main\n' "$key" "$src" "$suite" >/etc/apt/sources.list.d/storcli.list
cp -a "$first" "$src"
echo 'Install initial release'
apt-get -o APT::Update::Error-Mode=any update
apt-cache madison storcli
expect_candidate(){
  local found
  found="$(apt-cache policy storcli | awk '/Candidate:/ {print $2}')"
  echo "APT candidate $found, expected $1"
  test "$found" = "$1"
}
expect_install(){
  local found c=/opt/MegaRAID/storcli/storcli64
  found="$(dpkg-query -W -f='${Version}' storcli)"
  echo "Installed $found, expected $1"
  test "$found" = "$1"
  test "$(dpkg-query -W -f='${db:Status-Status}' storcli)" = installed
  test -L /usr/bin/storcli64
  test -x /usr/bin/storcli64
  test "$(readlink -f /usr/bin/storcli64)" = "$c"
  test "$(stat -c '%a:%u:%g' "$c")" = 755:0:0
  test "$(dpkg-query -L storcli | grep -c -e '^/etc/apt' -e '^/var/lib/storcli-apt' || :)" = 0
  test ! -e /usr/bin/storcli-apt
  test ! -e /usr/local/sbin/storcli-apt
  test ! -e /var/lib/storcli-apt
  test ! -e /etc/apt/apt.conf.d/91storcli-local
  test ! -e /etc/apt/sources.list.d/storcli-local.list
  test ! -e /etc/apt/preferences.d/storcli-local
  if apt-config dump | grep -i storcli; then echo 'Unexpected helper config' >&2; exit 1; fi
  if dpkg-query -W -f='${db:Status-Status}' storcli-apt 2>/dev/null |grep -q installed; then echo 'Unexpected helper' >&2; exit 1; fi
}
expect_candidate "$old"
apt-get install -y storcli
expect_install "$old"
echo 'Replace archive, inject invalid signature, ensure previous index remains usable'
mv "$src" /tmp/prev
cp -a "$second" "$src"
# Modify the signed text but keep the clear-sign framing valid.
sed -i '0,/^$/s/^$/\nX-Test: tampered/' "$src/dists/$suite/InRelease"
if apt-get -o APT::Update::Error-Mode=any update >/tmp/failure.log 2>&1; then echo "APT returned success with a warning, checking signature diagnosis"; fi
cat /tmp/failure.log
grep -Eiq 'signature|bad signature|BADSIG|invalid signed file|not signed|gpg error|failed to verify' /tmp/failure.log
expect_candidate "$old"
expect_install "$old"
echo 'Restore valid signed index and upgrade'
cp "$second/dists/$suite/InRelease" "$src/dists/$suite/InRelease"
apt-get -o APT::Update::Error-Mode=any update
apt-cache madison storcli | tee /tmp/madison
grep -Fq "$old" /tmp/madison
grep -Fq "$new" /tmp/madison
expect_candidate "$new"
apt upgrade -y
expect_install "$new"
echo 'Explicit rollback'
apt-get -y --allow-downgrades install storcli="$old"
expect_install "$old"
echo 'Hold and release'
apt-mark hold storcli
apt-mark showhold | grep -Fx storcli
apt-get update
apt-get -y upgrade
expect_install "$old"
apt-mark unhold storcli
if apt-mark showhold | grep -Fx storcli; then echo 'Hold was not cleared'; exit 1; fi
echo 'Reject tampered package under valid metadata'
p="$src/pool/main/s/storcli/storcli_${new}_amd64.deb"
test -e "$p"
apt-get clean
cp "$p" /tmp/clean.deb
printf 'invalid' >>"$p"
if apt-get -y install storcli="$new" >/tmp/badpackage.log 2>&1; then echo 'APT accepted modified package' >&2; exit 1; fi
cat /tmp/badpackage.log
grep -Eiq 'mismatch|unexpected size|sha256|hash sum|failed to fetch' /tmp/badpackage.log
expect_install "$old"
cp /tmp/clean.deb "$p"
apt-get clean
apt-get -y upgrade
expect_install "$new"
dpkg --audit
echo "CHECKS PASSED $suite"
