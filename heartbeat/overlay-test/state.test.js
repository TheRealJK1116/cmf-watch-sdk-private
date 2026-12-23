// node --test heartbeat/overlay-test
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const { HeartbeatState } = require(path.join(__dirname, '../desktop/server/src/main/resources/overlay/state.js'));

const live = { version: 1, connected: true, valid: true, bpm: 82, sensor: 'measuring', source: 'watch' };

test('a current reading is shown', () => {
  assert.deepStrictEqual(HeartbeatState.view(live, true, 100), { state: 'live', bpm: 82, status: 'Live' });
});

test('nothing old is shown as current', () => {
  for (const [message, open, silent] of [
    [live, false, 0],
    [live, true, HeartbeatState.SILENCE_MS + 1],
    [null, true, 0],
    [{ ...live, connected: false }, true, 0],
    [{ ...live, valid: false, bpm: null }, true, 0],
    [{ ...live, valid: false }, true, 0],
    [{ ...live, bpm: 0 }, true, 0],
    [{ ...live, version: 2 }, true, 0],
  ]) {
    const v = HeartbeatState.view(message, open, silent);
    assert.strictEqual(v.bpm, null);
    assert.notStrictEqual(v.state, 'live');
  }
});

test('demo data says so', () => {
  assert.strictEqual(HeartbeatState.view({ ...live, source: 'demo' }, true, 0).status, 'Demo data');
});
