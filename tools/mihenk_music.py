"""Original background track for Mihenk videos (fully synthesized, no samples).
Chill electronic, 104 BPM, A minor: Am - F - C - G. usage: music.py out.wav seconds"""
import sys, numpy as np
from scipy.signal import butter, sosfilt
from scipy.io import wavfile
SR = 44100
SEC = float(sys.argv[2]) if len(sys.argv) > 2 else 60
BPM = 104; BEAT = 60 / BPM; BAR = 4 * BEAT
N = int(SR * SEC)
rng = np.random.default_rng(7)
mixL = np.zeros(N); mixR = np.zeros(N)

def lp(x, f, o=2): return sosfilt(butter(o, f, 'low', fs=SR, output='sos'), x)
def hp(x, f, o=2): return sosfilt(butter(o, f, 'high', fs=SR, output='sos'), x)
def bp(x, f1, f2): return sosfilt(butter(2, [f1, f2], 'band', fs=SR, output='sos'), x)
def env(n, a, d, s, r, sl):
    e = np.zeros(n); A, D, R = int(a*SR), int(d*SR), int(r*SR)
    e[:A] = np.linspace(0, 1, A, False) if A else 1
    e[A:A+D] = np.linspace(1, s, max(D, 1), False)[:max(0, min(D, n-A))] if D else s
    e[A+D:] = s
    if R and n > R: e[-R:] *= np.linspace(1, 0, R)
    return e
def note(m): return 440 * 2 ** ((m - 69) / 12)
def saw(f, t): return 2 * ((t * f) % 1) - 1
def add(sig, start, pan=0.0, gain=1.0):
    i = int(start * SR)
    if i >= N: return
    sig = sig[:N - i] * gain
    mixL[i:i+len(sig)] += sig * (1 - pan) ** 0.5
    mixR[i:i+len(sig)] += sig * (1 + pan) ** 0.5 / 1.0

# chords (MIDI): Am, F, C, G (voicings around C4)
CH = [[57, 60, 64, 69], [53, 57, 60, 65], [55, 60, 64, 67], [55, 59, 62, 67]]
BASS = [45, 41, 48, 43]
bars = int(SEC / BAR) + 1
duck = np.ones(N)
for b in range(bars):
    t0 = b * BAR; ch = CH[b % 4]
    # pad: detuned saws, slow attack, lowpass
    n = int(BAR * SR) + int(0.4 * SR); t = np.arange(n) / SR
    pad = sum(saw(note(m) * (1 + dt), t) for m in ch for dt in (-0.004, 0.004)) / 8
    pad = lp(pad, 1400 if b % 8 < 4 else 1900, 2) * env(n, 0.35, 0.3, 0.8, 0.4, 0)
    add(pad, t0, pan=-0.2, gain=0.20); add(pad, t0 + 0.012, pan=0.2, gain=0.16)
    # bass: sine + a bit of saw, on beats 1 and 3 (and the "and" of 4)
    for k, (off, ln) in enumerate([(0, 1.6), (2, 1.2), (3.5, 0.45)]):
        n = int(ln * BEAT * SR); t = np.arange(n) / SR; f = note(BASS[b % 4])
        bs = (np.sin(2 * np.pi * f * t) + 0.25 * lp(saw(f, t), 600)) * env(n, 0.005, 0.15, 0.7, 0.08, 0)
        add(bs, t0 + off * BEAT, gain=0.32)
    # arp pluck (from bar 2): 8ths over chord tones, octave up
    if b >= 2:
        seq = [ch[0] + 12, ch[2] + 12, ch[1] + 12, ch[3] + 12, ch[2] + 12, ch[1] + 12, ch[3] + 12, ch[2] + 24]
        for k, m in enumerate(seq):
            n = int(0.45 * SR); t = np.arange(n) / SR; f = note(m)
            pl = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t)) * np.exp(-t * 9)
            add(pl, t0 + k * BEAT / 2, pan=(0.35 if k % 2 else -0.35), gain=0.07)
            add(pl * 0.5, t0 + k * BEAT / 2 + BEAT * 0.75, pan=(-0.35 if k % 2 else 0.35), gain=0.04)  # echo
    # drums (from bar 1)
    if b >= 1:
        for q in range(4):
            tb = t0 + q * BEAT
            # kick
            n = int(0.35 * SR); t = np.arange(n) / SR
            fk = 48 + 70 * np.exp(-t * 28)
            kick = np.sin(2 * np.pi * np.cumsum(fk) / SR) * np.exp(-t * 7.5) * np.minimum(1, (n - np.arange(n)) / (0.03 * SR))
            add(kick, tb, gain=0.55)
            i = int(tb * SR); dn = int(0.22 * SR)
            if i < N:
                seg = min(dn, N - i); duck[i:i+seg] = np.minimum(duck[i:i+seg], 0.55 + 0.45 * np.linspace(0, 1, seg))
            # clap on 2 and 4
            if q in (1, 3):
                n = int(0.25 * SR); t = np.arange(n) / SR
                cl = bp(rng.standard_normal(n), 900, 3500) * np.exp(-t * 18)
                add(cl, tb, gain=0.22)
            # hats on 8ths (offbeats louder)
            for h, g in ((0, 0.03), (0.5, 0.055)):
                n = int(0.06 * SR); t = np.arange(n) / SR
                ht = hp(rng.standard_normal(n), 7000) * np.exp(-t * 60)
                add(ht, tb + h * BEAT, pan=0.25, gain=g)
# sidechain ducking on pad/bass feel
L = mixL * duck; R = mixR * duck
# fades
fi, fo = int(1.5 * SR), int(3.0 * SR)
for x in (L, R):
    x[:fi] *= np.linspace(0, 1, fi); x[-fo:] *= np.linspace(1, 0, fo)
st = np.stack([L, R], 1); st /= np.max(np.abs(st)) / 0.89
wavfile.write(sys.argv[1], SR, (st * 32767).astype(np.int16))
print('ok', SEC, 's')
