// What the overlay may show, as a pure function so it can be tested (heartbeat/overlay-test).
(function (root) {
  const SILENCE_MS = 3000; // the server writes every second

  /**
   * message: the latest API message or null; open: the socket is open; silentMs: time since that message.
   * A number is returned only for a reading that is current. Never an old one.
   */
  function view(message, open, silentMs) {
    if (!open || !message || silentMs > SILENCE_MS) {
      return { state: 'offline', bpm: null, status: 'No connection to FMC Heartbeat' };
    }
    if (message.version !== 1) return { state: 'offline', bpm: null, status: 'Unsupported API version' };
    if (!message.connected) return { state: 'offline', bpm: null, status: 'Watch disconnected' };
    if (message.valid && typeof message.bpm === 'number' && message.bpm > 0) {
      return { state: 'live', bpm: message.bpm, status: message.source === 'demo' ? 'Demo data' : 'Live' };
    }
    const why = {
      off_wrist: 'Watch off wrist', wake_screen: 'Wake the watch', stopped: 'Sharing off',
      no_app: 'Watch app closed', closed: 'Watch app closed', paused: 'Paused', unsupported: 'Sensor unsupported',
      measuring: 'No signal',
    };
    return { state: 'stale', bpm: null, status: why[message.sensor] || 'Waiting for heart rate' };
  }

  root.HeartbeatState = { view: view, SILENCE_MS: SILENCE_MS };
})(typeof module === 'object' ? module.exports : window);
