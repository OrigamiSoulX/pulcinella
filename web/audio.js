// Microfono -> PCM16 16 kHz verso il server; voce dal server -> casse, con analizzatori per il blob.

const WORKLET = `
class Down extends AudioWorkletProcessor {
  constructor() { super(); this.ratio = sampleRate / 16000; this.pos = 0; this.out = new Int16Array(512); this.n = 0; }
  process(inputs) {
    const ch = inputs[0][0];
    if (!ch) return true;
    while (this.pos < ch.length) {
      const i = Math.floor(this.pos), f = this.pos - i;
      const a = ch[i], b = i + 1 < ch.length ? ch[i + 1] : a;
      const v = Math.max(-1, Math.min(1, a + (b - a) * f));
      this.out[this.n++] = v * 32767;
      if (this.n === this.out.length) { this.port.postMessage(this.out.slice().buffer, []); this.n = 0; }
      this.pos += this.ratio;
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor('down', Down);`;

export async function startMic(ctx, onChunk) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
  await ctx.audioWorklet.addModule(url);
  const src = ctx.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(ctx, 'down');
  node.port.onmessage = (e) => onChunk(e.data);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 512;
  src.connect(node);
  src.connect(analyser);
  // il worklet deve essere collegato all'uscita per girare: guadagno zero, nessun suono
  const mute = ctx.createGain();
  mute.gain.value = 0;
  node.connect(mute).connect(ctx.destination);
  return analyser;
}

export class Player {
  constructor(ctx) {
    this.ctx = ctx;
    this.analyser = ctx.createAnalyser();
    this.analyser.fftSize = 512;
    this.analyser.connect(ctx.destination);
    this.sources = new Set();
    this.endAt = 0;
    this.minGen = 0;
    this.gen = 0;
    this.glitches = []; // istanti (tempo AudioContext) in cui la voce si inceppa
    this.onDrain = () => {};
  }

  get playing() { return this.sources.size > 0; }

  // pacchetto: uint32 sampleRate, uint32 gen, uint32 n, n float32 istanti di "nodo", poi PCM16 mono
  play(buf) {
    const head = new DataView(buf, 0, 12);
    const sr = head.getUint32(0, true), gen = head.getUint32(4, true), n = head.getUint32(8, true);
    if (gen < this.minGen) return;
    this.gen = gen;
    const knots = new Float32Array(buf.slice(12, 12 + 4 * n));
    const pcm = new Int16Array(buf, 12 + 4 * n);
    const ab = this.ctx.createBuffer(1, pcm.length, sr);
    const data = ab.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) data[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = ab;
    src.connect(this.analyser);
    const at = Math.max(this.ctx.currentTime + 0.04, this.endAt);
    src.start(at);
    for (const k of knots) this.glitches.push(at + k);
    this.endAt = at + ab.duration;
    this.sources.add(src);
    src.onended = () => {
      this.sources.delete(src);
      if (!this.sources.size) this.onDrain(this.gen);
    };
  }

  // 0..1: picco breve attorno a ogni nodo della voce
  glitch() {
    const now = this.ctx.currentTime;
    this.glitches = this.glitches.filter((t) => t > now - 0.3);
    let g = 0;
    for (const t of this.glitches) {
      const d = now - t;
      if (d >= 0 && d < 0.25) g = Math.max(g, 1 - d / 0.25);
    }
    return g;
  }

  stop(gen) {
    this.minGen = gen;
    this.glitches = [];
    for (const s of this.sources) { s.onended = null; try { s.stop(); } catch {} }
    this.sources.clear();
    this.endAt = 0;
  }
}

export function level(analyser, buf) {
  if (!analyser) return 0;
  analyser.getByteTimeDomainData(buf);
  let s = 0;
  for (let i = 0; i < buf.length; i++) { const v = (buf[i] - 128) / 128; s += v * v; }
  return Math.min(1, Math.sqrt(s / buf.length) * 4);
}

export function bands(analyser, buf) {
  if (!analyser) return [0, 0, 0];
  analyser.getByteFrequencyData(buf);
  const n = buf.length;
  const avg = (a, b) => { let s = 0; for (let i = a; i < b; i++) s += buf[i]; return s / Math.max(1, b - a) / 255; };
  return [avg(0, (n * 0.08) | 0 || 1), avg((n * 0.08) | 0, (n * 0.3) | 0), avg((n * 0.3) | 0, (n * 0.7) | 0)];
}
