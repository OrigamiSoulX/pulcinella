import { startBlob } from './blob.js';
import { Player, startMic, level, bands } from './audio.js';

const $ = (id) => document.getElementById(id);
const view = { server: 'idle', ai: 0, mic: 0, bands: [0, 0, 0], glitch: 0 };
let player = null, micAnalyser = null, ws = null;
const tbuf = new Uint8Array(512), fbuf = new Uint8Array(256);

startBlob($('blob'), () => {
  if (player) {
    view.ai = level(player.analyser, tbuf);
    view.bands = bands(player.analyser, fbuf);
    view.glitch = player.glitch();
  }
  view.mic = level(micAnalyser, tbuf);
  // il corpo parla quando la voce suona davvero dalle casse
  const state = player?.playing ? 'speaking' : view.server === 'speaking' ? 'idle' : view.server;
  return { state, ai: view.ai, mic: view.mic, bands: view.bands, glitch: view.glitch };
});

let fade = null;
function caption(text, who) {
  const c = $('caption');
  c.textContent = text;
  c.className = 'on ' + who;
  clearTimeout(fade);
  fade = setTimeout(() => (c.className = ''), 6000);
}

function connect() {
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  ws.binaryType = 'arraybuffer';
  ws.onmessage = (e) => {
    if (typeof e.data !== 'string') { player.play(e.data); return; }
    const m = JSON.parse(e.data);
    if (m.type === 'state') view.server = m.state;
    else if (m.type === 'stop') player.stop(m.gen);
    else if (m.type === 'caption') caption(m.text, m.who);
  };
  ws.onclose = () => setTimeout(connect, 1500); // riconnessione automatica
}

async function enter() {
  try {
    const ctx = new AudioContext();
    await ctx.resume();
    player = new Player(ctx);
    player.onDrain = (gen) => ws?.readyState === 1 && ws.send(JSON.stringify({ type: 'played', gen }));
    micAnalyser = await startMic(ctx, (chunk) => ws?.readyState === 1 && ws.send(chunk));
    connect();
    $('gate').remove();
    try { await navigator.wakeLock?.request('screen'); } catch {}
  } catch (e) {
    console.error(e);
    $('err').textContent = 'Microfono non disponibile. Senza voce non c’è nessuno con cui parlare.';
  }
}

$('gate').addEventListener('click', enter);
if (new URLSearchParams(location.search).has('kiosk')) enter();
