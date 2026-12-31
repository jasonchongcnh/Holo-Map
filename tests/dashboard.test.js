'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { loadPage, descendants } = require('./browser-harness');
const firstFix = '$GPRMC,123519,A,4807.038,N,01131.000,E,22.4,84.4,230394,003.1,W';
const secondFix = '$GPRMC,123520,A,4807.040,N,01131.000,E,22.4,84.4,230394,003.1,W';

async function start(page, address = 'wss://gps.example.test/nmea') {
  page.get('bridgeUrl').value = address;
  await page.get('bridgeUrl').dispatch('change');
  await page.get('btnRecord').click();
  assert.equal(page.sockets.length, 1);
  page.sockets[0].open();
  return page.sockets[0];
}
function historyExports(page) { return descendants(page.get('historyList')).filter((el) => el.tagName === 'BUTTON' && /GPX|匯出/.test(el.textContent)); }

test('HTTPS requires an explicit secure Pi address rather than the GitHub host', async () => {
  const page = loadPage('bds_map.html');
  await page.get('btnRecord').click();
  assert.equal(page.sockets.length, 0);
  assert.match(page.get('status').className, /err/);
  page.get('bridgeUrl').value = 'ws://raspberrypi.local:8765';
  await page.get('btnRecord').click();
  assert.equal(page.sockets.length, 0);
  assert.match(page.get('status').className, /err/);
});

test('configured WSS endpoint is used and stop closes it without reconnecting', async () => {
  const page = loadPage('bds_map.html');
  const socket = await start(page, 'wss://gps.example.test/nmea');
  assert.equal(socket.url, 'wss://gps.example.test/nmea');
  socket.message(firstFix); socket.message(secondFix);
  await page.get('btnRecord').click();
  assert.equal(socket.closeCalls, 1);
  assert.equal(page.timeouts.size, 0);
  assert.equal(page.get('btnExport').disabled, false);
});

test('HTTP Pi-hosted page defaults to the local bridge host', async () => {
  const page = loadPage('bds_map.html', { url: 'http://raspberrypi.local:8000/bds_map.html' });
  await page.get('btnRecord').click();
  assert.equal(page.sockets.length, 1);
  assert.equal(page.sockets[0].url, 'ws://raspberrypi.local:8765/');
});

test('GGA following RMC preserves speed and heading', async () => {
  const page = loadPage('bds_map.html');
  const socket = await start(page);
  socket.message(firstFix);
  assert.equal(page.get('speed').textContent, '41.5 km/h');
  assert.equal(page.get('course').textContent, '84.4°');
  socket.message('$GPGGA,123520,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,');
  assert.equal(page.get('speed').textContent, '41.5 km/h');
  assert.equal(page.get('course').textContent, '84.4°');
});

test('quota failure retains stopped trip, warns before leaving, and exports recovery GPX', async () => {
  const page = loadPage('bds_map.html');
  const socket = await start(page);
  socket.message(firstFix); socket.message(secondFix);
  page.storage.fail = true;
  await page.get('btnRecord').click();
  assert.match(page.get('status').className, /err/);
  assert.equal(page.get('btnExport').disabled, false);
  assert.equal(historyExports(page).length, 1);
  const leaving = await page.event('beforeunload');
  assert.ok(leaving.defaultPrevented || leaving.returnValue !== undefined);
  await page.get('btnExport').click();
  assert.equal(page.downloads.length, 1);
  const xml = await page.downloads[0].blob.text();
  assert.equal((xml.match(/<trkpt /g) || []).length, 2);
  const backedUp = await page.event('beforeunload');
  assert.ok(!backedUp.defaultPrevented && backedUp.returnValue === undefined);
});

test('completed history remains exportable after a subsequent trip starts', async () => {
  const page = loadPage('bds_map.html');
  const socket = await start(page);
  socket.message(firstFix); socket.message(secondFix);
  await page.get('btnRecord').click();
  assert.equal(JSON.parse(page.stored.get('holo-map-tracks-v1')).length, 1);
  await page.get('btnRecord').click();
  await historyExports(page)[0].click();
  assert.equal(page.downloads.length, 1);
  assert.equal((await page.downloads[0].blob.text()).match(/<trkpt /g).length, 2);
});

test('malformed history and GeoJSON null coordinates do not become zero positions', async () => {
  const page = loadPage('bds_map.html', { storage: { 'holo-map-tracks-v1': JSON.stringify([{ name: 'bad', coordinates: [[null, 24], [121, 25]] }]) } });
  assert.equal(page.get('historyList').children.length, 0);
  const file = { name: 'bad.geojson', async text() { return JSON.stringify({ type: 'Feature', geometry: { type: 'LineString', coordinates: [[null, 24], [121, 25]] } }); } };
  page.get('routeFile').files = [file];
  await page.get('routeFile').dispatch('change');
  assert.equal(page.get('historyList').children.length, 0);
  assert.match(page.get('status').className, /err/);
});

async function startMqtt(page, settings = {}) {
  page.get('connMode').value = 'mqtt';
  await page.get('connMode').dispatch('change');
  page.get('mqttHost').value = settings.host ?? 'broker.example.test';
  page.get('mqttPort').value = settings.port ?? '8884';
  page.get('mqttTopic').value = settings.topic ?? 'holo-map/nmea';
  page.get('mqttTls').checked = settings.tls ?? true;
  if (settings.user) page.get('mqttUser').value = settings.user;
  if (settings.password) page.get('mqttPassword').value = settings.password;
  await page.get('btnRecord').click();
  return page.mqttClients[page.mqttClients.length - 1];
}

test('mobile fit padding leaves usable map width', async () => {
  const page = loadPage('bds_map.html', { width: 375 });
  const socket = await start(page);
  socket.message(firstFix); socket.message(secondFix);
  await page.get('btnFit').click();
  const padding = page.maps[0].lastFit.padding;
  assert.ok(typeof padding === 'number' ? padding * 2 < 375 : padding.left + padding.right < 375);
});

test('MQTT mode on HTTPS requires TLS, subscribes and renders live fixes', async () => {
  const page = loadPage('bds_map.html');
  page.get('connMode').value = 'mqtt';
  await page.get('connMode').dispatch('change');
  assert.equal(page.get('mqttSettings').style.display, 'block');
  assert.equal(page.get('wsSettings').style.display, 'none');
  assert.equal(page.get('mqttTls').checked, true, 'TLS defaults on for HTTPS pages');
  page.get('mqttHost').value = 'broker.example.test';
  page.get('mqttTls').checked = false;
  await page.get('btnRecord').click();
  assert.equal(page.mqttClients.length, 0);
  assert.match(page.get('status').className, /err/);
  page.get('mqttTls').checked = true;
  page.get('mqttPort').value = '8884';
  await page.get('btnRecord').click();
  assert.equal(page.mqttClients.length, 1);
  const client = page.mqttClients[0];
  assert.equal(client.host, 'broker.example.test');
  assert.equal(client.port, 8884);
  assert.equal(client.path, '/mqtt');
  assert.equal(client.connectOptions.useSSL, true);
  assert.equal(client.connectOptions.userName, undefined);
  client.succeed();
  assert.deepEqual(client.subscribed, ['holo-map/nmea']);
  assert.match(page.get('status').className, /ok/);
  client.message(firstFix);
  client.message(secondFix);
  assert.equal(page.get('coord').textContent, '48.117333, 11.516667');
  assert.equal(page.get('speed').textContent, '41.5 km/h');
  assert.equal(page.get('btnExport').disabled, false);
  await page.get('btnRecord').click();
  assert.equal(client.disconnectCalls, 1);
  assert.equal(JSON.parse(page.stored.get('holo-map-tracks-v1')).length, 1);
  assert.equal(page.timeouts.size, 0);
});

test('MQTT host and port inputs are validated before connecting', async () => {
  const page = loadPage('bds_map.html');
  page.get('connMode').value = 'mqtt';
  await page.get('connMode').dispatch('change');
  page.get('mqttTls').checked = true;
  page.get('mqttHost').value = 'wss://broker.example.test';
  await page.get('btnRecord').click();
  assert.equal(page.mqttClients.length, 0);
  assert.match(page.get('status').className, /err/);
  page.get('mqttHost').value = 'broker.example.test';
  for (const port of ['0', '65536', 'abc', '1e3']) {
    page.get('mqttPort').value = port;
    await page.get('btnRecord').click();
    assert.equal(page.mqttClients.length, 0, `port ${port} should be rejected`);
    assert.match(page.get('status').className, /err/);
  }
  page.get('mqttPort').value = '65535';
  await page.get('btnRecord').click();
  assert.equal(page.mqttClients.length, 1);
  assert.equal(page.mqttClients[0].port, 65535);
});

test('MQTT credentials are sent but the password is never persisted', async () => {
  const page = loadPage('bds_map.html');
  page.get('connMode').value = 'mqtt';
  await page.get('connMode').dispatch('change');
  page.get('mqttHost').value = 'broker.example.test';
  page.get('mqttPort').value = '8884';
  page.get('mqttTopic').value = 'holo/map';
  page.get('mqttTls').checked = true;
  page.get('mqttUser').value = 'pilot';
  page.get('mqttPassword').value = 'secret';
  for (const id of ['mqttHost', 'mqttPort', 'mqttTopic', 'mqttTls', 'mqttUser', 'mqttPassword']) await page.get(id).dispatch('change');
  await page.get('btnRecord').click();
  const client = page.mqttClients[0];
  assert.equal(client.connectOptions.userName, 'pilot');
  assert.equal(client.connectOptions.password, 'secret');
  const saved = page.stored.get('holo-map-mqtt-settings-v1');
  assert.deepEqual(JSON.parse(saved), { host: 'broker.example.test', port: '8884', topic: 'holo/map', tls: true, user: 'pilot' });
  assert.ok(!saved.includes('secret'));
  const reloaded = loadPage('bds_map.html', { storage: Object.fromEntries(page.stored) });
  assert.equal(reloaded.get('connMode').value, 'mqtt');
  assert.equal(reloaded.get('mqttHost').value, 'broker.example.test');
  assert.equal(reloaded.get('mqttPort').value, '8884');
  assert.equal(reloaded.get('mqttTopic').value, 'holo/map');
  assert.equal(reloaded.get('mqttTls').checked, true);
  assert.equal(reloaded.get('mqttUser').value, 'pilot');
  assert.equal(reloaded.get('mqttPassword').value, '');
});

test('MQTT reconnect replaces the client and ignores stale callbacks', async () => {
  const page = loadPage('bds_map.html');
  const first = await startMqtt(page);
  first.succeed();
  first.lose();
  assert.match(page.get('status').className, /err/);
  assert.equal(page.timeouts.size, 1);
  first.succeed();
  first.message(firstFix);
  assert.equal(page.timeouts.size, 1, 'stale callbacks must not schedule extra reconnects');
  assert.equal(page.get('coord').textContent, '—');
  const reconnect = [...page.timeouts.values()][0];
  page.timeouts.clear();
  reconnect();
  assert.equal(page.mqttClients.length, 2);
  const second = page.mqttClients[1];
  second.succeed();
  assert.deepEqual(second.subscribed, ['holo-map/nmea']);
  second.message(firstFix); second.message(secondFix);
  assert.equal(page.get('btnExport').disabled, false);
  await page.get('btnRecord').click();
  assert.equal(second.disconnectCalls, 1);
  assert.equal(page.timeouts.size, 0);
});

test('connection settings stay locked while recording', async () => {
  const page = loadPage('bds_map.html');
  await start(page);
  const ids = ['connMode', 'bridgeUrl', 'mqttHost', 'mqttPort', 'mqttTopic', 'mqttTls', 'mqttUser', 'mqttPassword'];
  for (const id of ids) assert.equal(page.get(id).disabled, true, `${id} should be disabled while recording`);
  await page.get('btnRecord').click();
  for (const id of ids) assert.equal(page.get(id).disabled, false, `${id} should be editable after stopping`);
  assert.equal(page.get('modeHint').style.display, 'block');
  assert.equal(page.get('modeHintMqtt').style.display, 'none');
});
