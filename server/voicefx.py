"""La voce come fantasma moderno: catena di effetti applicata a ogni frase, solo numpy.

Strati: il "nodo" (balbettii, vuoti, sillabe allungate), oscillazione da nastro, doppio basso,
sussurro spettrale, metallo (ring modulation, saturazione, bitcrush), spazio (pre-eco al contrario
e coda di riverbero scura). Funziona con qualsiasi motore di voce.
"""
from __future__ import annotations

import numpy as np

N_FFT = 1024
HOP = 256

PRESETS: dict[str, dict] = {
    "nessuno": {},
    "spettro": dict(
        stutter=0.08, dropout=0.03, stretch=0.04, wobble=0.004,
        dry=1.0, sub=0.35, sub_semitones=-7, whisper=0.22,
        ring=0.12, ring_hz=45, drive=1.5, bits=0, downsample=1,
        reverb=0.22, reverb_s=2.0, pre_echo=0.3,
    ),
    "fantasma": dict(
        stutter=0.18, dropout=0.06, stretch=0.08, wobble=0.008,
        dry=0.9, sub=0.5, sub_semitones=-6, whisper=0.4,
        ring=0.3, ring_hz=38, drive=2.5, bits=10, downsample=2,
        reverb=0.32, reverb_s=3.0, pre_echo=0.5,
    ),
    "rotto": dict(
        stutter=0.32, dropout=0.12, stretch=0.12, wobble=0.015,
        dry=0.85, sub=0.6, sub_semitones=-5, whisper=0.5,
        ring=0.5, ring_hz=60, drive=4.0, bits=7, downsample=3,
        reverb=0.38, reverb_s=3.5, pre_echo=0.6,
    ),
}


# ---- strumenti di base ---------------------------------------------------
def _window() -> np.ndarray:
    return np.hanning(N_FFT).astype(np.float32)


def stft(x: np.ndarray) -> np.ndarray:
    w = _window()
    x = np.pad(x, (N_FFT // 2, N_FFT // 2 + N_FFT))
    n = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return np.fft.rfft(x[idx] * w, axis=1)


def istft(S: np.ndarray, length: int) -> np.ndarray:
    w = _window()
    frames = np.fft.irfft(S, n=N_FFT, axis=1) * w
    out = np.zeros(HOP * (len(frames) - 1) + N_FFT, np.float64)
    norm = np.zeros_like(out)
    for i, f in enumerate(frames):
        out[i * HOP : i * HOP + N_FFT] += f
        norm[i * HOP : i * HOP + N_FFT] += w * w
    out /= np.maximum(norm, 1e-6)
    out = out[N_FFT // 2 : N_FFT // 2 + length]
    return np.pad(out, (0, max(0, length - len(out)))).astype(np.float32)


def time_stretch(x: np.ndarray, target_len: int) -> np.ndarray:
    """Phase vocoder: cambia la durata senza cambiare l'intonazione."""
    if len(x) < N_FFT or target_len < 2:
        return np.interp(np.linspace(0, len(x) - 1, max(target_len, 1)), np.arange(len(x)), x).astype(np.float32)
    S = stft(x)
    rate = len(x) / target_len
    steps = np.arange(0, len(S) - 1, rate)
    adv = 2 * np.pi * HOP * np.arange(S.shape[1]) / N_FFT
    phase = np.angle(S[0])
    out = np.empty((len(steps), S.shape[1]), np.complex128)
    mag = np.abs(S)
    ang = np.angle(S)
    for j, t in enumerate(steps):
        i = int(t)
        f = t - i
        out[j] = ((1 - f) * mag[i] + f * mag[i + 1]) * np.exp(1j * phase)
        d = ang[i + 1] - ang[i] - adv
        d -= 2 * np.pi * np.round(d / (2 * np.pi))
        phase = phase + adv + d
    return istft(out, target_len)


def pitch_shift(x: np.ndarray, semitones: float) -> np.ndarray:
    p = 2 ** (semitones / 12)
    y = time_stretch(x, max(2, int(len(x) * p)))
    return np.interp(np.linspace(0, len(y) - 1, len(x)), np.arange(len(y)), y).astype(np.float32)


def spectral_filter(x: np.ndarray, sr: int, low: float = 0, high: float | None = None) -> np.ndarray:
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    m = np.ones_like(f)
    if low:
        m *= 1 / (1 + (low / np.maximum(f, 1)) ** 4)
    if high:
        m *= 1 / (1 + (f / high) ** 4)
    return np.fft.irfft(X * m, n=len(x)).astype(np.float32)


def _fade(n: int, sr: int, ms: float = 6) -> np.ndarray:
    k = min(n // 2, int(sr * ms / 1000))
    e = np.ones(n, np.float32)
    if k > 0:
        r = np.linspace(0, 1, k, dtype=np.float32)
        e[:k] = r
        e[-k:] = r[::-1]
    return e


# ---- strati --------------------------------------------------------------
def knot(x: np.ndarray, sr: int, p: dict, rng: np.random.Generator) -> tuple[np.ndarray, list[float]]:
    """Il nodo: sui picchi delle sillabe la voce si inceppa, si svuota o si trascina."""
    hop = int(sr * 0.01)
    env = np.sqrt(np.convolve(x * x, np.ones(hop) / hop, "same"))[::hop]
    if len(env) < 5:
        return x, []
    thr = np.median(env) + 0.25 * (env.max() - np.median(env))
    peaks = [i for i in range(2, len(env) - 2) if env[i] > thr and env[i] == env[i - 2 : i + 3].max()]
    out: list[np.ndarray] = []
    glitches: list[float] = []
    cur = 0
    t_out = 0
    for i in peaks:
        pos = i * hop
        if pos < cur + int(sr * 0.25):  # mai due nodi attaccati
            continue
        r = rng.random()
        kind = None
        if r < p["stutter"]:
            kind = "stutter"
        elif r < p["stutter"] + p["dropout"]:
            kind = "dropout"
        elif r < p["stutter"] + p["dropout"] + p["stretch"]:
            kind = "stretch"
        if not kind:
            continue
        start = max(cur, pos - int(sr * 0.04))
        out.append(x[cur:start])
        t_out += start - cur
        glitches.append(t_out / sr)
        if kind == "stutter":
            g = int(sr * rng.uniform(0.06, 0.14))
            grain = x[start : start + g] * _fade(len(x[start : start + g]), sr)
            for _ in range(int(rng.integers(2, 4))):
                out.append(grain)
                t_out += len(grain)
            cur = start
        elif kind == "dropout":
            g = int(sr * rng.uniform(0.03, 0.08))
            seg = x[start : start + g].copy()
            seg *= 1 - _fade(len(seg), sr, 4)  # buco con bordi morbidi
            out.append(seg * 0.05)
            t_out += len(seg)
            cur = start + len(seg)
        else:
            g = int(sr * 0.16)
            seg = x[start : start + g]
            st = time_stretch(seg, int(len(seg) * rng.uniform(1.8, 2.6)))
            st = st * _fade(len(st), sr)
            out.append(st)
            t_out += len(st)
            cur = start + len(seg)
    out.append(x[cur:])
    return np.concatenate(out).astype(np.float32), glitches


def wobble(x: np.ndarray, sr: int, depth: float, rng: np.random.Generator) -> np.ndarray:
    """Intonazione che ondeggia lenta e irregolare, come un nastro stanco."""
    if depth <= 0:
        return x
    n = len(x)
    knots = rng.normal(0, 1, max(4, int(n / sr * 1.5) + 4))
    lfo = np.interp(np.linspace(0, len(knots) - 1, n), np.arange(len(knots)), knots)
    rate = 1 + depth * lfo
    pos = np.cumsum(rate)
    pos = pos / pos[-1] * (n - 1)
    return np.interp(pos, np.arange(n), x).astype(np.float32)


def whisper(x: np.ndarray, sr: int, rng: np.random.Generator) -> np.ndarray:
    """Rumore con l'inviluppo spettrale della voce: un respiro che parla."""
    S = stft(x)
    env = np.abs(S)
    k = np.ones(9) / 9
    env = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 1, env)
    N = stft(rng.normal(0, 1, len(x)).astype(np.float32))
    y = istft(N / (np.abs(N) + 1e-9) * env, len(x))
    return spectral_filter(y, sr, low=500)


def metal(x: np.ndarray, sr: int, p: dict) -> np.ndarray:
    t = np.arange(len(x)) / sr
    y = x * (1 - p["ring"] + p["ring"] * np.sin(2 * np.pi * p["ring_hz"] * t))
    d = p["drive"]
    y = np.tanh(d * y) / np.tanh(d)
    if p["downsample"] > 1:
        y = np.repeat(y[:: p["downsample"]], p["downsample"])[: len(x)]
    if p["bits"]:
        q = 2 ** (p["bits"] - 1)
        y = np.round(y * q) / q
    return y.astype(np.float32)


def reverb(x: np.ndarray, sr: int, seconds: float, rng: np.random.Generator) -> np.ndarray:
    n = int(sr * seconds)
    t = np.arange(n) / sr
    ir = rng.normal(0, 1, n) * np.exp(-t * 6.9 / seconds)
    ir = spectral_filter(ir.astype(np.float32), sr, low=120, high=3500)  # coda scura
    ir /= np.sqrt(np.sum(ir * ir)) + 1e-9
    m = len(x) + n - 1
    size = 1 << (m - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:m]
    return y.astype(np.float32)


# ---- catena --------------------------------------------------------------
def params(preset: str, overrides: dict | None = None) -> dict:
    p = dict(PRESETS.get(preset, {}))
    if p and overrides:
        p.update({k: v for k, v in overrides.items() if k in p})
    return p


def apply(audio: np.ndarray, sr: int, preset: str = "fantasma", style: str = "calmo",
          seed: int | None = None, overrides: dict | None = None) -> tuple[np.ndarray, list[float]]:
    """Ritorna (audio trasformato, istanti in secondi in cui la voce si inceppa)."""
    p = params(preset, overrides)
    x = np.asarray(audio, np.float32).reshape(-1)
    if not p or len(x) < sr // 10:
        return x, []
    rng = np.random.default_rng(seed)
    x = x / (np.abs(x).max() + 1e-9) * 0.8

    x, glitches = knot(x, sr, p, rng)
    x = wobble(x, sr, p["wobble"], rng)

    wh = p["whisper"] * (1.6 if style == "sussurrato" else 1.0)
    dry = p["dry"] * (0.7 if style == "sussurrato" else 1.0)
    sub = spectral_filter(pitch_shift(x, p["sub_semitones"]), sr, high=900)
    mix = dry * x + p["sub"] * sub + wh * whisper(x, sr, rng) * 0.6
    mix = mix / (np.abs(mix).max() + 1e-9) * 0.8
    m = dict(p)
    if style == "tagliente":
        m["drive"] = p["drive"] * 1.3
    y = metal(mix, sr, m)

    # spazio: coda di riverbero + pre-eco al contrario sulla prima sillaba
    wet = reverb(y, sr, p["reverb_s"], rng)
    out = np.zeros(len(wet), np.float32)
    out[: len(y)] += (1 - p["reverb"]) * y
    out += p["reverb"] * wet / (np.abs(wet).max() + 1e-9) * np.abs(y).max()
    pre = 0.0
    if p["pre_echo"] > 0:
        head = y[: int(sr * 0.4)]
        tail = reverb(head, sr, 1.2, rng)[::-1]
        tail = tail / (np.abs(tail).max() + 1e-9) * p["pre_echo"] * 0.5
        tail *= np.linspace(0, 1, len(tail)) ** 2  # sale fino alla voce
        k = int(sr * 0.6)
        tail = tail[-k:]
        out = np.concatenate([np.zeros(len(tail), np.float32), out])
        out[: len(tail)] += tail
        pre = len(tail) / sr
    # coda: al massimo ~0,9 s di riverbero dopo la voce, poi sfuma (dal vivo le frasi si accodano)
    end = min(len(out), int(pre * sr) + len(y) + int(sr * 0.9))
    out = out[:end]
    k = min(len(out) // 2, int(sr * 0.5))
    out[-k:] *= np.linspace(1, 0, k, dtype=np.float32) ** 2
    out = out / (np.abs(out).max() + 1e-9) * 0.9
    out *= _fade(len(out), sr, 15)
    return out.astype(np.float32), [g + pre for g in glitches]
