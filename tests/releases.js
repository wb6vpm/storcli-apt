'use strict';
// Run the repository's actual event handlers with local fixtures and no external dependencies.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const asset = name => fs.readFileSync(path.join(__dirname, '..', 'web', name), 'utf8');
const html = asset('index.html');
const script = new vm.Script(asset('releases.js'), {filename: 'web/releases.js'});
const origin = 'https://repo.storcli-apt.org';
const originals = origin + '/originals/';
const previewOriginals = 'https://archive.storcli-apt.org/';
const guide = 'https://storcli-apt.org/';
const systems = {'18.04':'bionic', '20.04':'focal', '22.04':'jammy', '24.04':'noble', '26.04':'resolute'};
const old = {upstream:'007.3603.0000.0000', version:'007.3603.0000.0000-1', phase:37, source_sha256:'3'.repeat(64), executable_sha256:'5'.repeat(64),
  date:'2025-10-30', suites:['bionic','jammy'], sha256:'a'.repeat(64), vendor_deb_sha256:'1'.repeat(64)};
const newer = {upstream:'007.3909.0000', version:'007.3909.0000-2', phase:40, source_sha256:'4'.repeat(64), executable_sha256:'6'.repeat(64),
  date:'2026-10-30', suites:['jammy','noble'], sha256:'b'.repeat(64), vendor_deb_sha256:'2'.repeat(64)};
const revised = {...newer, version:'007.3909.0000-10', suites:['noble'], sha256:'c'.repeat(64)};
const catalog = {origin, guide, systems, rows:[old, newer, revised], preview:false, previewPackages:false};
const filename = row => 'storcli_' + row.version + '_amd64.deb';

class Element {
  constructor(text = '', value = '') {
    this.children = [];
    this.textContent = text;
    this.value = value;
    this.dataset = {};
    this.checked = false;
    this.classes = new Set();
    this.classList = {toggle:(name, on) => on ? this.classes.add(name) : this.classes.delete(name)};
  }
  append(node) { this.children.push(node); return node; }
  add(option) { this.append(option); }
  replaceChildren() { this.children = []; }
  insertRow() { return this.append(new Element()); }
  insertCell() { return this.append(new Element()); }
  querySelector() { return this.children[0]; }
  setAttribute(key, value) { this[key] = value; }
  removeAttribute(key) { delete this[key]; }
  change(value) { this.value = value; this.onchange(); }
  get text() { return this.textContent + this.children.map(child => child.text).join(''); }
}

function page(data, search = '') {
  const dom = Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m => [m[1], new Element()]));
  dom.zipChecksums.href = html.match(/id="zipChecksums" href="([^"]+)"/)[1];
  dom.latestUrl.append(new Element());
  const create = () => new Element();
  const document = {getElementById:id => dom[id], createElement:create, createElementNS:create,
    querySelectorAll:selector => [...html.matchAll(/<a\b[^>]*>/g)]
      .filter(m => m[0].includes(selector.slice(1, -1))).map(create)};
  const location = new URL((data?.preview ? 'https://preview.example/repo/' : origin + '/') + search);
  const history = {replaceState:(_, __, href) => { location.href = href; }};
  const copied = [];
  const navigator = {clipboard:{writeText:text => copied.push(text)}};
  script.runInNewContext({document, location, history, navigator, URL, URLSearchParams, Option:Element,
    window:{repository:data}, setTimeout:() => 0, clearTimeout:() => {}});
  return {...dom, location, copied};
}

async function assertCopy(ui, button, text) {
  ui.copied.length = 0;
  await button.onclick();
  assert.deepEqual(ui.copied, [text]);
}

function checkZipLinks(actions, phase, archived, base = originals) {
  const zip = 'STORCLI_SAS3.5_P' + phase + '.zip';
  const links = actions.children[1].children;
  assert.equal(links.length, archived ? 2 : 1);
  assert.equal(links[0].text, 'Download original ZIP');
  if (archived) {
    assert.equal(links[0].href, base + zip);
    assert.equal(links[0].title, zip + ' from ' + new URL(base).host);
    assert.equal(links[0].download, zip);
    assert(links[0]['aria-label'].includes('P' + phase + ' from the StorCLI APT archive'));
    assert.equal(links[1].text, 'Broadcom');
  }
  const vendor = links.at(-1);
  assert.equal(vendor.href, 'https://docs.broadcom.com/docs-and-downloads/host-bus-adapters/' +
    'host-bus-adapters-common-files/sas_sata_nvme_12g_p' + phase + '/' + zip);
  assert(vendor['aria-label'].includes('P' + phase + ' directly from Broadcom'));
  assert(links.every(link => link.rel === 'noreferrer'));
}

async function check(ui, suite, expected) {
  const rows = ui.versionsList.children;
  const query = suite ? '?suite=' + suite : '';
  assert.equal(ui.installation.href, guide + query + '#install');
  assert.equal(ui.latest.hidden, !suite || !expected.length);
  if (!ui.latest.hidden) {
    const latest = origin + '/downloads/' + suite + '/latest/';
    assert.equal(ui.latestDownload.href, latest);
    assert.equal(ui.latestDownload.download, filename(expected[0]));
    await assertCopy(ui, ui.latestUrl, latest);
  } else {
    assert(!ui.latestDownload.href && !ui.latestDownload.download && !ui.latestUrl.onclick);
  }
  assert.equal(ui.showHashes.disabled, !expected.length);
  if (!expected.length) {
    assert.equal(rows.length, 1);
    assert.equal(rows[0].children[0].colSpan, 6);
    assert.match(rows[0].text, /No compatible packages/);
    return;
  }
  assert.equal(rows.length, expected.length * 2);
  for (const [index, row] of expected.entries()) {
    const [version, phase, date, downloadHash, originalHash, actions] = rows[index * 2].children;
    const [select, download] = actions.children[0].children;
    const detail = rows[index * 2 + 1];
    const verify = version.children.find(n => n.className === 'verify-toggle');
    assert.equal(verify['aria-controls'], detail.id);
    assert(detail.hidden);
    verify.onclick();
    assert(!detail.hidden);
    assert.equal(verify['aria-expanded'], 'true');
    const zip = 'STORCLI_SAS3.5_P' + row.phase + '.zip';
    checkZipLinks(actions, row.phase, true);
    const section = detail.children[0].children[0];
    const hashes = section.children[2].children;
    assert.equal(hashes.length, 4);
    assert(hashes[0].text.includes(zip));
    const expectedHashes = [row.source_sha256, row.vendor_deb_sha256, row.sha256, row.executable_sha256];
    for (const [i, item] of hashes.entries()) {
      assert(item.text.includes(expectedHashes[i]));
      await assertCopy(ui, item.children[1], expectedHashes[i]);
    }
    const block = section.children[3].children.find(n => n.className === 'terminal');
    const commands = block.children[1].text;
    assert(expectedHashes.every(hash => commands.includes(hash)));
    assert(commands.includes(zip) && commands.includes(filename(row)));
    assert(commands.includes('F16EA96DBEEDE53C72FA9D6D43CE04FB871C1697'));
    assert(commands.includes('cmp original.bin rebuilt.bin'));
    assert(!commands.includes('sudo'));
    await assertCopy(ui, block.children[0].children[0], commands + '\n');
    verify.onclick();
    assert(detail.hidden);
    assert.equal(verify['aria-expanded'], 'false');
    assert.equal(version.textContent, row.version);
    assert.equal(phase.text, 'P' + row.phase);
    assert.equal(date.children[0].dateTime, row.date);
    const target = new URL(guide + query + '#install');
    target.searchParams.set('version', row.version);
    assert.equal(select.href, target.href);
    assert.equal(download.download, filename(row));
    assert.equal(download.href, origin + (suite ? '/downloads/' + suite + '/' + row.version + '/' :
      '/pool/main/s/storcli/' + filename(row)));
    for (const [cell, file, digest] of [[downloadHash, filename(row), row.sha256],
      [originalHash, 'storcli_' + row.upstream + '_all.deb', row.vendor_deb_sha256]]) {
      assert(cell.text.includes(file) && cell.text.includes(digest));
      await assertCopy(ui, cell.children[0], digest);
    }
  }
}

async function test() {
  assert(!html.includes(previewOriginals));
  for (const phase of [36, 37, 38, 39, 40, 41, 100]) {
    const archived = [37, 38, 39, 40].includes(phase);
    const {versionsList} = page({...catalog, rows:[{...newer, phase}]});
    const [row, detail] = versionsList.children;
    checkZipLinks(row.children[5], phase, archived);
    assert.equal(detail.text.includes('our archive'), archived);
  }
  for (const bad of [{phase:'40;whoami'}, {executable_sha256:null}, {version:newer.version+';whoami'},
                     {source_sha256:'?'}, {upstream:'007.3909.0000;foo'}]) {
    const invalid = page({...catalog, rows:[{...newer, ...bad}]});
    assert.equal(invalid.versionsList.children.length, 1);
    assert(invalid.versionsList.text.includes('Verification unavailable'));
    assert.equal(invalid.versionsList.children[0].children[5].children.length, 1);
  }
  const ui = page(catalog);
  assert(ui.preview.hidden);
  assert.equal(ui.zipChecksums.href, originals + 'SHA256SUMS');
  await check(ui, null, [revised, newer, old]);
  assert.match(ui.versionsList.children[0].children[0].text, /Ubuntu 24\.04/);
  ui.showHashes.checked = true;
  ui.showHashes.onchange();
  assert(ui.versionsList.classes.has('expanded-hashes'));
  for (const [os, rows] of [['24.04', [revised, newer]], ['22.04', [newer, old]],
    ['18.04', [old]], ['20.04', []], ['26.04', []], ['auto', [revised, newer, old]]]) {
    ui.system.change(os);
    const suite = systems[os] || null;
    assert.equal(ui.location.searchParams.get('suite'), suite);
    await check(ui, suite, rows);
  }
  await check(page(catalog, '?suite=jammy'), 'jammy', [newer, old]);
  for (const query of ['?suite=unknown', '?suite=', '?suite=jammy&suite=noble'])
    await check(page(catalog, query), null, []);
  for (const attached of [false, true]) {
    const preview = page({...catalog, preview:true, previewPackages:attached, guide:'../'}, '?suite=jammy');
    assert(!preview.preview.hidden);
    assert.equal(preview.latest.hidden, !attached);
    const actions = preview.versionsList.children[0].children[5];
    const [select, download] = actions.children[0].children;
    assert.equal(preview.zipChecksums.href, previewOriginals + 'SHA256SUMS');
    checkZipLinks(actions, newer.phase, true, previewOriginals);
    assert.equal(select.href, 'https://preview.example/?suite=jammy&version=' + newer.version + '#install');
    if (attached) {
      const local = '../preview-packages/' + filename(newer);
      assert.equal(download.href, local);
      assert.equal(preview.latestDownload.href, local);
      await assertCopy(preview, preview.latestUrl, origin + '/downloads/jammy/latest/');
    } else {
      assert(download.disabled && !download.href && !preview.latestDownload.href);
    }
  }
}

test().catch(error => { console.error(error); process.exitCode = 1; });
