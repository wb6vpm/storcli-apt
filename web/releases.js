'use strict';

const el = id => document.getElementById(id);
const system = el('system');
const list = el('versionsList');
const toggle = el('showHashes');
const dateFormat = new Intl.DateTimeFormat('en-US', {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC'
});

function add(parent, tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  parent.append(node);
  return node;
}

function icon(parent, name) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const use = document.createElementNS(ns, 'use');
  svg.setAttribute('aria-hidden', 'true');
  use.setAttribute('href', '#' + name);
  svg.append(use);
  parent.append(svg);
}

let noticeTimer;
async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    window.prompt('Copy this value', text);
    return;
  }
  clearTimeout(noticeTimer);
  el('notice').textContent = 'Copied to clipboard';
  noticeTimer = setTimeout(() => { el('notice').textContent = ''; }, 1800);
}

function checksum(cell, kind, filename, digest) {
  cell.dataset.label = kind + ' SHA-256';
  if (!/^[0-9a-f]{64}$/.test(digest)) {
    add(cell, 'span', 'Unavailable');
    return;
  }
  const button = add(cell, 'button', '', 'hash');
  button.type = 'button';
  button.title = filename + '\n' + digest;
  button.setAttribute('aria-label', 'Copy ' + kind + ' SHA-256 for ' + filename);
  add(button, 'span', digest.slice(0, 8) + '...' + digest.slice(-6), 'digest-short');
  add(button, 'code', digest, 'digest-full');
  icon(button, 'copy');
  add(cell, 'small', filename, 'hash-file');
  button.onclick = () => copy(digest);
}

// The publisher checks the same Broadcom key and signer in scripts/vendor.py.
// Only fixed filenames, validated numeric fields and SHA-256 digests enter Bash.
const signer = 'F16EA96DBEEDE53C72FA9D6D43CE04FB871C1697';
const keyHash = 'e1e0009b53f0138fa251ae34cf726da11208321b6ef926677c27b51c453c172b';

function verificationScript(row, zip, original, download) {
  return `bash <<'STORCLI_VERIFY'
set -euo pipefail
sha256sum --check <<'FILES'
${row.source_sha256}  ${zip}
${row.sha256}  ${download}
FILES

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
zip="$PWD/${zip}"
package="$PWD/${download}"
cd "$work"

# Read only the original Ubuntu package, detached signature and public key.
unzip -p "$zip" '*/Ubuntu/${original}' > original.deb
unzip -p "$zip" '*/Ubuntu/${original}.sig' > original.sig
unzip -p "$zip" '*/Ubuntu/pubKey.asc' > pubKey.asc
sha256sum --check <<'ORIGINAL'
${row.vendor_deb_sha256}  original.deb
${keyHash}  pubKey.asc
ORIGINAL

# Verify the exact signer in an isolated keyring.
gpg=(gpg --no-options --batch --no-tty --no-autostart --homedir "$work")
"\${gpg[@]}" --dearmor -o vendor.gpg pubKey.asc
"\${gpg[@]}" --no-default-keyring --keyring "$work/vendor.gpg" \\
  --no-auto-key-retrieve --status-fd 1 --verify original.sig original.deb > status
awk '
  $1 == "[GNUPG:]" && $2 == "VALIDSIG" { count++; key=$3 }
  $1 == "[GNUPG:]" && $2 ~ /^(EXPKEYSIG|EXPSIG|REVKEYSIG|BADSIG|ERRSIG|KEYEXPIRED|SIGEXPIRED)$/ { bad=1 }
  END { exit (bad || count != 1 || key != "${signer}") }
' status

# Extract both programs without installing or executing them.
path=./opt/MegaRAID/storcli/storcli64
dpkg-deb --fsys-tarfile original.deb | tar -xOf - "$path" > original.bin
dpkg-deb --fsys-tarfile "$package" | tar -xOf - "$path" > rebuilt.bin
echo '${row.executable_sha256}  original.bin' | sha256sum --check
cmp original.bin rebuilt.bin
echo 'P${row.phase} verified. The Broadcom signature is valid and both executables are identical.'
STORCLI_VERIFY`;
}

// Add a phase only after checking the public archive copy against catalog.json.
const archivedPhases = new Set([37, 38, 39, 40]);
// The private guide preview runs without the repository's /originals/ route.
const originals = new URL(window.repository?.preview
  ? 'https://archive.storcli-apt.org/'
  : 'https://repo.storcli-apt.org/originals/');

function addZipLinks(cell, phase, zip) {
  const upstream = 'https://docs.broadcom.com/docs-and-downloads/host-bus-adapters/' +
    'host-bus-adapters-common-files/sas_sata_nvme_12g_p' + phase + '/' + zip;
  const links = add(cell, 'div', '', 'zip-links');
  const archived = archivedPhases.has(phase);
  if (archived) {
    const archive = add(links, 'a', 'Download original ZIP', 'download-zip');
    archive.href = new URL(zip, originals).href;
    archive.download = zip;
    archive.rel = 'noreferrer';
    archive.title = zip + ' from ' + originals.host;
    archive.setAttribute('aria-label', 'Download original ZIP for P' + phase + ' from the StorCLI APT archive');
  }
  const vendor = add(links, 'a', archived ? 'Broadcom' : 'Download original ZIP', 'vendor-link');
  vendor.href = upstream;
  vendor.rel = 'noreferrer';
  vendor.title = zip + ' from docs.broadcom.com';
  vendor.setAttribute('aria-label', 'Download original ZIP for P' + phase + ' directly from Broadcom');
  icon(vendor, 'external');
}

function addVerification(row, tr, version, cell, download) {
  const digests = [row.source_sha256, row.vendor_deb_sha256, row.sha256, row.executable_sha256];
  if (!Number.isSafeInteger(row.phase) || row.phase < 1 ||
      !/^007\.\d{4}\.\d{4}(?:\.\d{4})?$/.test(row.upstream) ||
      !row.version.startsWith(row.upstream + '-') || !/^[1-9]\d*$/.test(row.version.slice(row.upstream.length + 1)) ||
      !digests.every(d => typeof d === 'string' && /^[0-9a-f]{64}$/.test(d))) {
    add(version, 'small', 'Verification unavailable', 'availability');
    return;
  }
  const zip = 'STORCLI_SAS3.5_P' + row.phase + '.zip';
  const original = 'storcli_' + row.upstream + '_all.deb';
  addZipLinks(cell, row.phase, zip);

  const togglePanel = add(version, 'button', 'Verify authenticity', 'verify-toggle');
  togglePanel.type = 'button';
  icon(togglePanel, 'chevron');
  togglePanel.setAttribute('aria-label', 'Verify authenticity of ' + row.version);
  const detail = list.insertRow();
  detail.className = 'verification-row';
  detail.id = 'verify-' + row.version.replaceAll('.', '-');
  detail.hidden = true;
  togglePanel.setAttribute('aria-controls', detail.id);
  togglePanel.setAttribute('aria-expanded', 'false');
  togglePanel.onclick = () => {
    detail.hidden = !detail.hidden;
    togglePanel.setAttribute('aria-expanded', String(!detail.hidden));
    tr.classList.toggle('verifying', !detail.hidden);
  };
  const wide = detail.insertCell();
  wide.colSpan = 6;
  const panel = add(wide, 'section', '', 'verification');
  panel.setAttribute('aria-label', 'Verify StorCLI ' + row.version);
  add(panel, 'h2', 'P' + row.phase + ' checksums');
  add(panel, 'p', 'We calculated these SHA-256 checksums. ' +
    (archivedPhases.has(row.phase) ? 'The ZIP checksum applies to both our archive and the direct Broadcom download. ' : '') +
    'Broadcom signed the Ubuntu package inside the ZIP. We repackaged it for amd64 without changing the executable.');
  const hashes = add(panel, 'div', '', 'checksums');
  for (const [name, file, digest] of [
    ['Original Broadcom ZIP', zip, row.source_sha256],
    ['Original Ubuntu package', original, row.vendor_deb_sha256],
    ['StorCLI APT package', download, row.sha256],
    ['Executable in both packages', 'storcli64', row.executable_sha256]
  ]) {
    const item = add(hashes, 'div', '', 'file-hash');
    const label = add(item, 'div', name);
    add(label, 'code', file);
    const button = add(item, 'button', '', 'copy-hash');
    button.type = 'button';
    button.setAttribute('aria-label', 'Copy SHA-256 for ' + file);
    add(button, 'code', digest);
    icon(button, 'copy');
    button.onclick = () => copy(digest);
  }
  const instructions = add(panel, 'details', '', 'instructions');
  add(instructions, 'summary', 'Verify the signature and compare both executables');
  add(instructions, 'p', 'Save the ZIP and our .deb in the same folder using the filenames above. Open a terminal there and run these commands with Bash, GnuPG, unzip, dpkg-deb and standard Ubuntu tools. No sudo or installation is needed.');
  add(instructions, 'p', 'Check the Broadcom signing fingerprint against a source you trust. The temporary keyring may produce a trust warning. The commands check the exact key and stop on a mismatch.');
  add(instructions, 'code', signer.match(/.{4}/g).join(' '), 'fingerprint');
  const block = add(instructions, 'div', '', 'terminal');
  const toolbar = add(block, 'div', 'Bash', 'terminal-bar');
  const copyButton = add(toolbar, 'button', 'Copy commands');
  copyButton.type = 'button';
  icon(copyButton, 'copy');
  const commands = verificationScript(row, zip, original, download);
  copyButton.onclick = () => copy(commands + '\n');
  const pre = add(block, 'pre', '');
  pre.tabIndex = 0;
  add(pre, 'code', commands);
  add(instructions, 'p', 'Look for the final "P' + row.phase + ' verified" message. If it is missing, stop and check the errors before installing anything.');
}


function newestFirst(a, b) {
  // Classic versions have three or four fixed-width numeric fields plus a revision.
  if (a.upstream !== b.upstream) return a.upstream > b.upstream ? -1 : 1;
  return Number(b.version.split('-')[1]) - Number(a.version.split('-')[1]);
}

function start({rows, systems, origin, guide, preview, previewPackages}) {
  const guideURL = new URL(guide, location.href);
  const aboutURL = new URL('about.html', guideURL);
  const canDownload = !preview || previewPackages;
  const releases = Object.keys(systems).sort().reverse();
  const params = new URLSearchParams(location.search).getAll('suite');
  const requestedOS = params.length === 1 && releases.find(os => systems[os] === params[0]);
  const available = rows.slice().sort(newestFirst);
  document.querySelectorAll('[data-guide]').forEach(a => { a.href = guideURL.href; });
  document.querySelectorAll('[data-about]').forEach(a => { a.href = aboutURL.href; });
  el('warranty').href = aboutURL.href + '#warranty';
  el('docs').href = guideURL.href + '#docs';
  el('preview').hidden = !preview;
  if (preview) {
    el('zipChecksums').href = new URL('SHA256SUMS', originals).href;
    el('state').textContent = previewPackages
      ? 'The .deb downloads are test builds. The public APT repository is offline.'
      : 'The .deb downloads and APT installation are unavailable in this preview.';
    el('latestUrl').querySelector('span').textContent = 'Copy planned latest URL';
  }
  system.add(new Option('All Ubuntu LTS releases', 'auto'));
  for (const os of releases) system.add(new Option('Ubuntu ' + os + ' LTS (' + systems[os] + ')', os));
  if (params.length && !requestedOS) {
    const unknown = new Option('Unsupported Ubuntu release', '');
    unknown.disabled = true;
    system.add(unknown);
    system.value = '';
  } else {
    system.value = requestedOS || 'auto';
  }
  system.disabled = false;

  function render() {
    const all = system.value === 'auto';
    const suite = systems[system.value];
    const selected = all ? available : available.filter(row => suite && row.suites.includes(suite));
    const guideLink = new URL(guideURL);
    if (suite) guideLink.searchParams.set('suite', suite);
    guideLink.hash = 'install';
    el('installation').href = guideLink.href;
    el('available').textContent = selected.length + (selected.length === 1 ? ' version' : ' versions') +
      ' for Ubuntu amd64';
    list.replaceChildren();
    toggle.disabled = !selected.length;
    list.classList.toggle('expanded-hashes', toggle.checked);
    const filename = row => 'storcli_' + row.version + '_amd64.deb';
    const alias = version => origin + '/downloads/' + suite + '/' + version + '/';
    function downloadURL(row, latest = false) {
      if (preview) return '../preview-packages/' + filename(row);
      if (suite) return alias(latest ? 'latest' : row.version);
      return origin + '/pool/main/s/storcli/' + filename(row);
    }

    const latestBtn = el('latestUrl');
    const latestLink = el('latestDownload');
    el('latest').hidden = !(suite && selected.length && canDownload);
    if (!el('latest').hidden) {
      latestLink.href = downloadURL(selected[0], true);
      latestLink.download = filename(selected[0]);
      latestLink.title = filename(selected[0]);
      latestBtn.title = alias('latest');
      latestBtn.onclick = () => copy(latestBtn.title);
    } else {
      latestLink.removeAttribute('href');
      latestLink.removeAttribute('download');
      latestLink.title = latestBtn.title = '';
      latestBtn.onclick = null;
    }
    if (!selected.length) {
      const cell = list.insertRow().insertCell();
      cell.colSpan = 6;
      cell.textContent = 'No compatible packages for this release. Choose another Ubuntu release to see available versions.';
      return;
    }
    for (const row of selected) {
      const tr = list.insertRow();
      const version = tr.insertCell();
      version.textContent = row.version;
      if (all && row.suites.length < releases.length) {
        const valid = releases.filter(os => row.suites.includes(systems[os])).join(', ');
        add(version, 'small', 'Ubuntu ' + valid, 'availability');
      }
      tr.insertCell().textContent = 'P' + row.phase;
      const date = add(tr.insertCell(), 'time', dateFormat.format(new Date(row.date)));
      date.dateTime = row.date;
      checksum(tr.insertCell(), 'Download', filename(row), row.sha256);
      checksum(tr.insertCell(), 'Broadcom', 'storcli_' + row.upstream + '_all.deb', row.vendor_deb_sha256);
      const actionCell = tr.insertCell();
      const actions = add(actionCell, 'div', '', 'release-actions');
      const use = add(actions, 'a', 'Select', 'pin');
      guideLink.searchParams.set('version', row.version);
      use.href = guideLink.href;
      use.setAttribute('aria-label', 'Select ' + row.version + ' in the APT installation guide');
      const download = add(actions, canDownload ? 'a' : 'button', '', 'download-deb');
      icon(download, 'download');
      add(download, 'span', 'Download .deb');
      download.setAttribute('aria-label', 'Download .deb for ' + row.version);
      if (canDownload) {
        download.href = downloadURL(row);
        download.download = download.title = filename(row);
      } else {
        download.disabled = true;
      }
      addVerification(row, tr, version, actionCell, filename(row));
    }
  }

  toggle.onchange = () => list.classList.toggle('expanded-hashes', toggle.checked);
  system.onchange = () => {
    const url = new URL(location.href);
    if (systems[system.value]) url.searchParams.set('suite', systems[system.value]);
    else url.searchParams.delete('suite');
    render();
    history.replaceState(null, '', url.href);
  };
  render();
}

if (window.repository) start(window.repository);
else el('available').textContent = 'Could not load the release catalog.';
