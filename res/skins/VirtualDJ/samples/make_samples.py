#!/usr/bin/env python3
"""Generate the VirtualDJ skin sampler banks (macOS only: uses `say` and `afconvert`).

Writes one sub-folder per bank plus `VDJ_Sampler_Bank.xml`, a Mixxx sampler
bank that maps every pad to its [SamplerN] group.
"""

import math
import os
import random
import shutil
import struct
import subprocess
import tempfile
import wave

SR = 44100
HERE = os.path.dirname(os.path.abspath(__file__))
random.seed(7)


def write_wav(path, samples, gain=0.9):
    peak = max((abs(s) for s in samples), default=1.0) or 1.0
    scale = gain / peak
    with wave.open(path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(b"".join(
            struct.pack("<h", max(-32767, min(32767, int(s * scale * 32767))))
            for s in samples))


def read_wav(path):
    with wave.open(path) as wf:
        raw = wf.readframes(wf.getnframes())
    return [v / 32768.0 for v in struct.unpack("<%dh" % (len(raw) // 2), raw)]


def speak(text, voice="Fred", rate=190, pitch_shift=1.0):
    with tempfile.TemporaryDirectory() as tmp:
        aiff = os.path.join(tmp, "v.aiff")
        wav = os.path.join(tmp, "v.wav")
        subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", aiff, text], check=True)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@%d" % SR, "-c", "1", aiff, wav],
                       check=True)
        data = read_wav(wav)
    if pitch_shift != 1.0:
        out = []
        pos = 0.0
        while pos < len(data) - 1:
            i = int(pos)
            frac = pos - i
            out.append(data[i] * (1 - frac) + data[i + 1] * frac)
            pos += pitch_shift
        data = out
    while data and abs(data[-1]) < 0.002:
        data.pop()
    return data


def echo(data, delay=0.18, feedback=0.4, repeats=4):
    d = int(delay * SR)
    out = data + [0.0] * (d * repeats)
    for r in range(1, repeats + 1):
        amp = feedback ** r
        for i, s in enumerate(data):
            out[i + d * r] += s * amp
    return out


def mix(*tracks):
    n = max(len(t) for t in tracks)
    out = [0.0] * n
    for t in tracks:
        for i, s in enumerate(t):
            out[i] += s
    return out


def pad_to(data, seconds):
    return data + [0.0] * max(0, int(seconds * SR) - len(data))


def place(buf, sound, at, amp=1.0):
    start = int(at * SR)
    for i, s in enumerate(sound):
        if start + i < len(buf):
            buf[start + i] += s * amp


# ---------- drum / synth building blocks ----------

def kick(f_start=150.0, f_end=45.0, decay=10.0, dur=0.45):
    phase, out = 0.0, []
    for i in range(int(SR * dur)):
        t = i / SR
        f = f_end + (f_start - f_end) * math.exp(-t * 28.0)
        phase += 2 * math.pi * f / SR
        out.append(math.tanh(1.4 * math.sin(phase)) * math.exp(-t * decay))
    return out


def hat(decay=35.0, dur=0.25):
    prev, out = 0.0, []
    for i in range(int(SR * dur)):
        x = random.uniform(-1.0, 1.0)
        out.append((x - prev) * math.exp(-i / SR * decay))
        prev = x
    return out


def snare(tone=190.0, decay=14.0, dur=0.35):
    return [math.sin(2 * math.pi * tone * i / SR) * math.exp(-i / SR * 22.0) * 0.7
            + random.uniform(-1, 1) * math.exp(-i / SR * decay) * 0.8
            for i in range(int(SR * dur))]


def clap(dur=0.3):
    out = [0.0] * int(SR * dur)
    for burst in (0.0, 0.012, 0.024):
        for j in range(int(0.2 * SR)):
            idx = int(burst * SR) + j
            if idx < len(out):
                out[idx] += random.uniform(-1, 1) * math.exp(-j / SR * (60 if burst < 0.02 else 18))
    return out


def tone(freq, dur, wave_type="saw", decay=4.0, attack=0.005):
    out = []
    for i in range(int(SR * dur)):
        t = i / SR
        p = (freq * t) % 1.0
        if wave_type == "saw":
            s = 2 * p - 1
        elif wave_type == "square":
            s = 1.0 if p < 0.5 else -1.0
        else:
            s = math.sin(2 * math.pi * freq * t)
        out.append(s * min(1.0, t / attack) * math.exp(-t * decay))
    return out


def chord(freqs, dur, wave_type="saw", decay=4.0):
    return mix(*[tone(f, dur, wave_type, decay) for f in freqs])


def bass(freq=55.0, dur=0.6):
    out = []
    for i in range(int(SR * dur)):
        t = i / SR
        p = 2 * math.pi * freq * t
        s = math.sin(p) + 0.5 * math.sin(2 * p) + 0.25 * math.sin(3 * p)
        out.append(math.tanh(s) * min(1.0, t / 0.01) * math.exp(-t * 3.5))
    return out


def beat_loop(bpm, bars=1, with_clap=True, with_hat=True):
    beat = 60.0 / bpm
    buf = [0.0] * int(SR * beat * 4 * bars)
    for b in range(4 * bars):
        place(buf, kick(), b * beat)
        if with_hat:
            place(buf, hat(40), b * beat + beat / 2, 0.4)
        if with_clap and b % 2 == 1:
            place(buf, clap(), b * beat, 0.7)
    return buf


def note(n):
    return 440.0 * 2 ** ((n - 69) / 12.0)


# ---------- AUDIO FX ----------

def air_horn():
    out = []
    for i in range(int(SR * 1.6)):
        t = i / SR
        if t < 0.18:
            env = min(1.0, t / 0.01) * min(1.0, (0.18 - t) / 0.02)
        elif 0.22 <= t < 0.40:
            env = min(1.0, (t - 0.22) / 0.01) * min(1.0, (0.40 - t) / 0.02)
        elif 0.45 <= t < 1.55:
            env = min(1.0, (t - 0.45) / 0.015) * math.exp(-max(0.0, t - 1.1) * 5.0)
        else:
            env = 0.0
        val = sum(math.sin(2 * math.pi * f * t) + 0.5 * math.sin(4 * math.pi * f * t)
                  for f in (466.16, 587.33, 698.46, 932.33))
        out.append(math.tanh(val * 0.6) * env)
    return out


def siren():
    phase, out, dur = 0.0, [], 2.0
    for i in range(int(SR * dur)):
        t = i / SR
        phase += 2 * math.pi * (650.0 + 450.0 * math.sin(2 * math.pi * 1.5 * t)) / SR
        out.append(math.tanh(1.5 * math.sin(phase)) * min(1.0, t / 0.05) * min(1.0, (dur - t) / 0.15))
    return out


def explosion():
    lp, out = 0.0, []
    for i in range(int(SR * 2.0)):
        t = i / SR
        lp += (0.02 + 0.35 * math.exp(-t * 4.0)) * (random.uniform(-1, 1) - lp)
        sub = math.sin(2 * math.pi * (90 * math.exp(-t * 3.0) + 30) * t) * math.exp(-t * 2.5)
        out.append((lp * 1.4 + sub * 0.9) * min(1.0, t / 0.005) * math.exp(-t * 1.8))
    return out


def applause():
    dur = 2.2
    out = [0.0] * int(SR * dur)
    for _ in range(180):
        place(out, [random.uniform(-1, 1) * math.exp(-j / SR * random.uniform(25, 55))
                    for j in range(int(0.08 * SR))],
              random.uniform(0.0, dur - 0.15), random.uniform(0.3, 1.0))
    return [s * min(1.0, i / SR / 0.2) * min(1.0, (dur - i / SR) / 0.4) for i, s in enumerate(out)]


def laugh():
    return echo(speak("Ha ha ha ha ha!", "Fred", 260), 0.12, 0.25, 2)


def thunder():
    lp, out = 0.0, []
    for i in range(int(SR * 2.4)):
        t = i / SR
        noise = random.uniform(-1, 1)
        lp += 0.035 * (noise - lp)
        out.append(noise * math.exp(-t * 18.0) * 0.8
                   + lp * (0.6 + 0.4 * math.sin(2 * math.pi * 2.3 * t)) * math.exp(-t * 1.1) * 2.5)
    return out


def gun_shot():
    lp, out = 0.0, []
    for i in range(int(SR * 0.9)):
        t = i / SR
        noise = random.uniform(-1, 1)
        lp += 0.15 * (noise - lp)
        out.append(math.sin(2 * math.pi * 140 * math.exp(-t * 35) * t) * math.exp(-t * 25)
                   + noise * math.exp(-t * 45.0) + lp * math.exp(-t * 5.5) * 0.5)
    return out


def heart_beat():
    out = [0.0] * int(SR * 1.6)
    for at, freq, amp in ((0.05, 58, 1.0), (0.28, 48, 0.7), (0.85, 58, 1.0), (1.08, 48, 0.7)):
        place(out, [math.sin(2 * math.pi * freq * j / SR) * math.exp(-j / SR * 18.0)
                    for j in range(int(0.22 * SR))], at, amp)
    return out


# ---------- I KNOW THIS (hook-style loops, 123 BPM) ----------

def hook_anchor():
    beat = 60.0 / 123
    buf = beat_loop(123, 2)
    for i, n in enumerate((69, 69, 72, 69, 67, 67, 64, 67)):
        place(buf, chord([note(n), note(n + 4), note(n + 7)], beat * 0.9, "saw", 5), i * beat, 0.35)
    return buf


def hook_opus():
    beat = 60.0 / 123
    buf = [0.0] * int(SR * beat * 8)
    arp = (57, 60, 64, 69, 64, 60)
    for i in range(32):
        place(buf, tone(note(arp[i % len(arp)] + 12), beat * 0.3, "square", 9), i * beat / 4, 0.4)
    return mix(buf, beat_loop(123, 2, with_clap=False))


def hook_clap():
    beat = 60.0 / 123
    buf = [0.0] * int(SR * beat * 8)
    for b in range(8):
        place(buf, clap(), b * beat)
        place(buf, clap(), b * beat + beat * 0.75, 0.5)
    return buf


def hook_nation():
    beat = 60.0 / 123
    buf = beat_loop(123, 2)
    for i, n in enumerate((40, 40, 43, 40, 45, 43, 40, 38)):
        place(buf, [math.tanh(3 * s) for s in tone(note(n), beat * 0.8, "saw", 3)], i * beat, 0.6)
    return buf


# ---------- VIDEOS (audio part) ----------

def countdown():
    buf = [0.0] * int(SR * 5.5)
    for i, word in enumerate(("Five", "Four", "Three", "Two", "One")):
        place(buf, tone(1000, 0.08, "sine", 30), i * 1.0, 0.5)
        place(buf, speak(word, "Fred", 200), i * 1.0 + 0.1)
    place(buf, air_horn()[: int(SR * 0.5)], 5.0, 0.6)
    return buf


def dancer_loop(bpm, double=False):
    loop = beat_loop(bpm, 2)
    if double:
        beat = 60.0 / bpm
        for b in range(8):
            place(loop, hat(20, 0.3), b * beat + beat / 4, 0.25)
            place(loop, bass(note(36 + (b % 2) * 3), beat * 0.5), b * beat, 0.4)
    return loop


# ---------- LOOPMASTERS (128 BPM 2-bar rhythmic loops, repeat=1) ----------

def lm_loop(bpm=128.0, bars=2):
    beat = 60.0 / bpm
    return [0.0] * int(SR * beat * 4 * bars), beat

def lm_dom_kick():
    buf, beat = lm_loop()
    k = kick(165, 46, 9.0, 0.42)
    for b in range(8):
        place(buf, k, b * beat, 1.0)
    return buf

def lm_tight_kick():
    buf, beat = lm_loop()
    k = kick(195, 56, 17.0, 0.25)
    for b in range(8):
        place(buf, k, b * beat, 1.0)
    return buf

def lm_clack_kick():
    buf, beat = lm_loop()
    k = mix(kick(220, 50, 14.0, 0.3), hat(90, 0.04))
    for step in (0, 1, 2, 2.75, 3.5, 4, 5, 6, 6.75, 7.5):
        place(buf, k, step * beat, 0.95 if step % 1 == 0 else 0.75)
    return buf

def lm_pure_808_kick():
    buf, beat = lm_loop()
    k = kick(115, 36, 3.8, 0.65)
    for b in range(8):
        place(buf, k, b * beat, 1.0)
    return buf

def lm_techno_hat():
    buf, beat = lm_loop()
    ch = hat(55, 0.12)
    oh = hat(14, 0.32)
    for i in range(16):
        place(buf, oh if i % 2 == 1 else ch, i * beat * 0.5, 0.9 if i % 2 == 1 else 0.45)
    return buf

def lm_house_hat():
    buf, beat = lm_loop()
    oh = hat(16, 0.30)
    ch = hat(65, 0.08)
    for b in range(8):
        place(buf, oh, (b + 0.5) * beat, 0.95)
        place(buf, ch, (b + 0.25) * beat, 0.3)
        place(buf, ch, (b + 0.75) * beat, 0.35)
    return buf

def lm_real_hat():
    buf, beat = lm_loop()
    ch1 = hat(60, 0.10)
    ch2 = hat(42, 0.14)
    for i in range(32):
        amp = 0.85 if i % 4 == 0 else (0.6 if i % 2 == 0 else 0.35)
        place(buf, ch2 if i % 4 == 2 else ch1, i * beat * 0.25, amp)
    return buf

def lm_garage_hats():
    buf, beat = lm_loop()
    ch = hat(58, 0.10)
    oh = hat(18, 0.28)
    # UK garage swing on 16ths
    for b in range(8):
        place(buf, ch, b * beat, 0.55)
        place(buf, ch, (b + 0.30) * beat, 0.45)
        place(buf, oh, (b + 0.52) * beat, 0.9)
        place(buf, ch, (b + 0.82) * beat, 0.5)
    return buf

def lm_funky_perc():
    buf, beat = lm_loop()
    hi = snare(340, 24, 0.16)
    lo = snare(210, 18, 0.20)
    cl = clap(0.18)
    pattern = [(0.0, hi, 0.8), (0.5, lo, 0.7), (0.75, hi, 0.6), (1.0, cl, 0.85),
               (1.75, lo, 0.75), (2.25, hi, 0.7), (2.5, lo, 0.8), (3.0, cl, 0.9), (3.5, hi, 0.75)]
    for bar in (0, 4):
        for step, snd, amp in pattern:
            place(buf, snd, (bar + step) * beat, amp)
    return buf

def lm_dm_perc():
    buf, beat = lm_loop()
    rim = tone(820, 0.06, "square", 45)
    tom = kick(280, 110, 18, 0.18)
    ch = hat(50, 0.09)
    for i in range(32):
        if i % 4 == 0:
            place(buf, tom, i * beat * 0.25, 0.75)
        if i % 8 in (2, 5, 7):
            place(buf, rim, i * beat * 0.25, 0.8)
        if i % 2 == 1:
            place(buf, ch, i * beat * 0.25, 0.4)
    return buf

def lm_hypno_topper():
    buf, beat = lm_loop()
    ch = hat(48, 0.12)
    oh = hat(15, 0.28)
    cl = clap(0.22)
    blip = tone(note(76), 0.12, "sine", 18)
    for b in range(8):
        place(buf, ch, b * beat, 0.45)
        place(buf, oh, (b + 0.5) * beat, 0.8)
        if b % 2 == 1:
            place(buf, cl, b * beat, 0.85)
        if b % 2 == 0:
            place(buf, blip, (b + 0.75) * beat, 0.5)
    return buf

def lm_taka_snare():
    buf, beat = lm_loop()
    sn = snare(195, 13, 0.28)
    ghost = snare(230, 26, 0.14)
    for b in range(8):
        if b % 2 == 1:
            place(buf, sn, b * beat, 0.95)
        place(buf, ghost, (b + 0.75) * beat, 0.4)
        if b in (3, 7):
            place(buf, ghost, (b + 0.5) * beat, 0.55)
    return buf

def lm_pump_bass():
    buf, beat = lm_loop()
    notes = [33, 33, 33, 33, 36, 36, 38, 38]
    for b, n in enumerate(notes):
        place(buf, bass(note(n), beat * 0.45), (b + 0.5) * beat, 0.95)
        place(buf, bass(note(n), beat * 0.30), b * beat, 0.55)
    return buf

def lm_deep_sky_bass():
    buf, beat = lm_loop()
    pattern = [(0.0, 36, 0.7), (0.75, 36, 0.6), (1.5, 39, 0.8), (2.25, 41, 0.6),
               (3.0, 39, 0.7), (4.0, 36, 0.7), (4.75, 34, 0.6), (5.5, 36, 0.9), (6.75, 39, 0.7)]
    for step, n, dur_b in pattern:
        place(buf, bass(note(n), beat * dur_b), step * beat, 0.95)
    return buf

def lm_disco_bass():
    buf, beat = lm_loop()
    roots = [38, 38, 41, 41, 43, 43, 41, 40]
    for b, r in enumerate(roots):
        place(buf, bass(note(r), beat * 0.42), b * beat, 0.9)
        place(buf, bass(note(r + 12), beat * 0.42), (b + 0.5) * beat, 0.8)
    return buf

def lm_persistant_bass():
    buf, beat = lm_loop()
    pattern = [(0.0, 40), (0.5, 40), (1.0, 40), (1.75, 43), (2.5, 40), (3.25, 38),
               (4.0, 40), (4.5, 40), (5.0, 43), (5.75, 45), (6.5, 43), (7.25, 40)]
    for step, n in pattern:
        place(buf, bass(note(n), beat * 0.45), step * beat, 0.95)
    return buf


BANKS = [
    ("DROPS", False, [
        ("Hey", lambda: echo(speak("Hey!", "Fred", 170, 0.95))),
        ("Yeah Baby", lambda: echo(speak("Yeah, baby!", "Fred", 170, 0.95))),
        ("Ready For This", lambda: echo(speak("Are you ready for this?", "Fred", 180))),
        ("Put Your Hands Up", lambda: echo(speak("Put your hands up!", "Fred", 180))),
        ("Lets Go", lambda: echo(speak("Let's go!", "Fred", 170, 0.95))),
        None,
    ]),
    ("I KNOW THIS", True, [
        ("Anchor", hook_anchor),
        ("Opus", hook_opus),
        ("Clap", hook_clap),
        ("Nation", hook_nation),
        None,
        None,
    ]),
    ("LOOPMASTERS", True, [
        ("DomKick", lm_dom_kick),
        ("TightKick", lm_tight_kick),
        ("ClackKick", lm_clack_kick),
        ("Pure808Kick", lm_pure_808_kick),
        ("TechnoHat", lm_techno_hat),
        ("HouseHat", lm_house_hat),
        ("RealHat", lm_real_hat),
        ("GarageHats", lm_garage_hats),
        ("FunkyPerc", lm_funky_perc),
        ("DMPerc", lm_dm_perc),
        ("HypnoTopper", lm_hypno_topper),
        ("TakaSnare", lm_taka_snare),
        ("PumpBass", lm_pump_bass),
        ("DeepSkyBass", lm_deep_sky_bass),
        ("DiscoBass", lm_disco_bass),
        ("PersistantBass", lm_persistant_bass),
    ]),
    ("AUDIO FX", False, [
        ("Air Horn", air_horn),
        ("Siren", siren),
        ("Explosion", explosion),
        ("Applause", applause),
        ("Laugh", laugh),
        ("Thunder", thunder),
        ("Gun Shot", gun_shot),
        ("Heart Beat", heart_beat),
    ]),
    ("VIDEOS", False, [
        ("Dancer", lambda: dancer_loop(101.5)),
        ("Dancers", lambda: dancer_loop(101.5, True)),
        ("1 2 3", lambda: echo(speak("One, two, three!", "Fred", 170), 0.2, 0.3, 2)),
        ("Countdown", countdown),
        ("Put Your Hands Up", lambda: echo(speak("Put your hands up in the air!", "Samantha", 180))),
        ("Make Some Noise", lambda: echo(speak("Make some noise!", "Samantha", 175))),
        ("Sing It", lambda: echo(speak("Sing it!", "Samantha", 170))),
        ("Everybody Dance Now", lambda: echo(speak("Everybody dance now!", "Fred", 180))),
    ]),
    ("PER-SONG", False, [None] * 8),
]


def main():
    xml = ['<?xml version="1.0" encoding="utf-8"?>', "<samplerbank>"]
    sampler = 0
    for bank, repeat, pads in BANKS:
        # Looping banks get their own folder so Mixxx sees new track locations
        # and does not reuse the cached analysis of the former one-shots.
        shutil.rmtree(os.path.join(HERE, bank), ignore_errors=True)
        folder = os.path.join(HERE, bank + " Loops" if repeat else bank)
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        rep = 1 if repeat else 0
        for pad in pads:
            sampler += 1
            group = "[Sampler%d]" % sampler
            if pad is None:
                xml.append('  <sampler group="%s"/>' % group)
                continue
            name, make = pad
            path = os.path.join(folder, name + ".wav")
            write_wav(path, make())
            # Relative to this folder, so the bank works wherever Mixxx is installed.
            location = os.path.relpath(path, HERE).replace(os.sep, "/")
            xml.append('  <sampler group="%s" location="%s" repeat="%d"/>' % (group, location, rep))
            print(group, bank, name, f"repeat={rep}")
    xml.append("</samplerbank>")
    with open(os.path.join(HERE, "VDJ_Sampler_Bank.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(xml) + "\n")


if __name__ == "__main__":
    main()
