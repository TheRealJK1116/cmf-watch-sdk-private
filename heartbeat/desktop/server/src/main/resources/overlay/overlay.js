// OBS browser source. Options are query parameters (heartbeat/docs/obs.md).
(function () {
  const q = new URLSearchParams(location.search);
  const card = document.getElementById('card');
  const el = (id) => document.getElementById(id);
  const preset = ['minimal', 'hud', 'medical', 'compact', 'gd'].includes(q.get('preset')) ? q.get('preset') : 'minimal';
  document.body.className = 'preset-' + preset;

  const colour = (v) => (/^([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(v) ? '#' + v : CSS.supports('color', v) ? v : null);
  for (const [param, name] of [['color', '--fg'], ['accent', '--accent'], ['bg', '--bg']]) {
    const c = q.get(param) && colour(q.get(param));
    if (c) card.style.setProperty(name, c);
  }
  if (q.get('font')) card.style.setProperty('--font', JSON.stringify(q.get('font').slice(0, 60)) + ', system-ui');
  const scale = Math.min(8, Math.max(0.25, Number(q.get('scale')) || 1));
  card.style.setProperty('--scale', scale);
  const showGraph = q.has('graph') ? q.get('graph') !== '0' : preset === 'medical' || preset === 'hud';
  const showStatus = q.get('status') !== '0';
  const graph = el('graph');
  graph.hidden = !showGraph;
  el('status').hidden = !showStatus;
  const windowMs = Math.min(3600, Math.max(30, Number(q.get('seconds')) || 120)) * 1000;

  let message = null;
  let receivedAt = 0;
  let open = false;
  let samples = []; // {timestamp, bpm}, server clock
  let socket = null;
  let retry = 500;

  function render() {
    const now = performance.now();
    const v = HeartbeatState.view(message, open, now - receivedAt);
    card.dataset.state = v.state;
    card.classList.toggle('demo', !!message && message.source === 'demo');
    el('bpm').textContent = v.bpm === null ? '--' : String(v.bpm);
    el('bpm').dataset.text = el('bpm').textContent;
    el('status').textContent = v.status;
    // one beat of the animation per heartbeat
    if (v.bpm !== null) card.style.setProperty('--beat', (60 / v.bpm).toFixed(2) + 's');
    if (showGraph) draw(message ? message.serverTime + (now - receivedAt) : 0);
  }

  function draw(now) {
    const ratio = (window.devicePixelRatio || 1);
    const w = Math.round(graph.clientWidth * ratio);
    const h = Math.round(graph.clientHeight * ratio);
    if (!w || !h) return;
    if (graph.width !== w || graph.height !== h) { graph.width = w; graph.height = h; }
    const g = graph.getContext('2d');
    g.clearRect(0, 0, w, h);
    samples = samples.filter((s) => s.timestamp >= now - windowMs);
    if (samples.length === 0) return;
    const values = samples.map((s) => s.bpm);
    const low = Math.min(...values) - 5;
    const high = Math.max(...values) + 5;
    g.strokeStyle = getComputedStyle(card).getPropertyValue('--accent');
    g.lineWidth = 2 * ratio * scale;
    g.lineJoin = 'round';
    g.beginPath();
    let last = -Infinity;
    for (const s of samples) {
      const x = w - ((now - s.timestamp) / windowMs) * w;
      const y = h - ((s.bpm - low) / (high - low)) * (h - 4) - 2;
      // a gap stays a gap: missing readings are not joined up
      if (s.timestamp - last > 3000) g.moveTo(x, y); else g.lineTo(x, y);
      last = s.timestamp;
    }
    g.stroke();
  }

  function add(s) {
    if (!samples.length || s.timestamp > samples[samples.length - 1].timestamp) samples.push(s);
  }

  function connect() {
    socket = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
    socket.onopen = () => {
      open = true;
      retry = 500;
      if (!showGraph) return;
      fetch('/api/v1/history?seconds=' + windowMs / 1000)
        .then((r) => r.json())
        .then((h) => {
          samples = h.samples.concat(samples).sort((a, b) => a.timestamp - b.timestamp)
            .filter((s, i, all) => i === 0 || s.timestamp !== all[i - 1].timestamp);
        })
        .catch(() => {});
    };
    socket.onmessage = (event) => {
      try {
        message = JSON.parse(event.data);
      } catch (e) {
        return;
      }
      receivedAt = performance.now();
      if (message.valid) add({ timestamp: message.timestamp, bpm: message.bpm });
      render();
    };
    socket.onclose = () => {
      open = false;
      message = null;
      render();
      setTimeout(connect, retry);
      retry = Math.min(retry * 2, 5000);
    };
  }

  setInterval(render, 500);
  connect();
})();
