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
    el('state').textContent = previewPackages
      ? 'Downloads are test builds. The public APT repository is offline.'
      : 'Downloads and APT installation are unavailable in this preview.';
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
      const actions = add(tr.insertCell(), 'div', '', 'release-actions');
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
