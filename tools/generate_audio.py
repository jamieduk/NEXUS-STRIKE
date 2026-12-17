#!/usr/bin/env python3
"""Procedurally generate all CC0 sound effects and music for Nexus Strike.

Everything is synthesized from scratch with numpy - no external samples.
Run:  python tools/generate_audio.py
"""
from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "audio"


def t_axis(duration):
    return np.arange(int(SR * duration), dtype=np.float64) / SR


def env_exp(duration, decay=5.0, attack=0.005):
    t = t_axis(duration)
    a = np.clip(t / max(attack, 1e-5), 0.0, 1.0)
    return a * np.exp(-t * decay)


def env_adsr(duration, a=0.01, d=0.1, s=0.7, r=0.1):
    n = int(SR * duration)
    t = np.arange(n) / SR
    env = np.ones(n)
    ai = int(a * SR)
    di = int(d * SR)
    ri = int(r * SR)
    si = max(n - ai - di - ri, 0)
    parts = []
    if ai:
        parts.append(np.linspace(0, 1, ai, endpoint=False))
    if di:
        parts.append(np.linspace(1, s, di, endpoint=False))
    if si:
        parts.append(np.full(si, s))
    if ri:
        parts.append(np.linspace(s, 0, ri))
    env = np.concatenate(parts)[:n]
    if len(env) < n:
        env = np.pad(env, (0, n - len(env)))
    return env


def noise(n, rng):
    return rng.standard_normal(n)


def lowpass(x, cutoff):
    """One-pole low-pass."""
    cutoff = max(20.0, min(cutoff, SR * 0.45))
    a = math.exp(-2.0 * math.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc = (1 - a) * x[i] + a * acc
        y[i] = acc
    return y


def highpass(x, cutoff):
    return x - lowpass(x, cutoff)


def bandpass(x, lo, hi):
    return lowpass(highpass(x, lo), hi)


def sine_sweep(duration, f0, f1, curve=1.0):
    t = t_axis(duration)
    x = t / max(duration, 1e-6)
    f = f0 + (f1 - f0) * (x ** curve)
    phase = 2 * math.pi * np.cumsum(f) / SR
    return np.sin(phase)


def square(freq, duration, duty=0.5):
    t = t_axis(duration)
    return np.where((t * freq) % 1.0 < duty, 1.0, -1.0)


def saw(freq, duration):
    t = t_axis(duration)
    return 2.0 * ((t * freq) % 1.0) - 1.0


def mix_to_len(parts, duration):
    n = int(SR * duration)
    out = np.zeros(n)
    for start, sig, gain in parts:
        s = int(SR * start)
        if s >= n:
            continue
        seg = sig[: n - s] * gain
        out[s : s + len(seg)] += seg
    return out


def stereo(left, right, gain=0.9):
    left = np.asarray(left, dtype=np.float64)
    right = np.asarray(right, dtype=np.float64)
    peak = max(np.max(np.abs(left)), np.max(np.abs(right)), 1e-6)
    left = left / peak * gain
    right = right / peak * gain
    return np.stack((left, right), axis=1)


def write_wav(name, stereo_data):
    data = np.clip(stereo_data, -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2")
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / name), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"  wrote {name} ({len(data) / SR:.2f}s)")


def mono(name, sig, gain=0.9, pan=0.0):
    sig = np.asarray(sig, dtype=np.float64)
    l = sig * math.sqrt((1 - pan) * 0.5) if pan else sig
    r = sig * math.sqrt((1 + pan) * 0.5) if pan else sig
    if pan:
        l *= math.sqrt(2)
        r *= math.sqrt(2)
    write_wav(name, stereo(l, r, gain))


def add_reverb(sig, delay=0.11, decay=0.35, taps=4):
    out = sig.copy()
    d = int(SR * delay)
    for k in range(1, taps + 1):
        off = d * k
        if off >= len(sig):
            break
        out[off:] += sig[: len(sig) - off] * (decay ** k)
    return out


def make_sfx():
    rng = np.random.default_rng(42)

    # Pulse rifle - tight, punchy sci-fi shot
    d = 0.22
    n = int(SR * d)
    body = sine_sweep(d, 1500, 180, 0.55) * env_exp(d, 16.0, 0.002)
    body += sine_sweep(d, 420, 90, 0.8) * env_exp(d, 12.0, 0.001) * 0.55
    crack = bandpass(noise(n, rng), 900, 6500) * env_exp(d, 38.0, 0.001) * 0.85
    tail = add_reverb(body * 0.9 + crack, 0.07, 0.28, 3)
    mono("rifle.wav", tail, 0.86)

    # Enemy / bot rifle: slightly deeper and shorter
    body = sine_sweep(d, 1050, 150, 0.5) * env_exp(d, 19.0, 0.002)
    crack = bandpass(noise(n, rng), 600, 4200) * env_exp(d, 32.0, 0.001) * 0.85
    mono("rifle_enemy.wav", add_reverb(body + crack, 0.08, 0.25, 3), 0.76)

    # Scatter shotgun - heavy boom
    d = 0.52
    n = int(SR * d)
    boom = sine_sweep(d, 220, 45, 0.4) * env_exp(d, 7.0, 0.001) * 1.15
    blast = lowpass(noise(n, rng), 2400) * env_exp(d, 11.0, 0.001) * 1.1
    crack = highpass(noise(n, rng), 2000) * env_exp(d, 45.0, 0.001) * 0.6
    mono("shotgun.wav", add_reverb(np.tanh((boom + blast + crack) * 1.2), 0.12, 0.3, 4), 0.92)

    # Reload: mag out click, slide, mag in clack, charge
    d = 0.95
    parts = []
    click = bandpass(noise(int(SR * 0.04), rng), 900, 4200) * env_exp(0.04, 70)
    parts.append((0.0, click, 0.8))
    parts.append((0.2, click * 0.7, 0.6))
    slide = bandpass(noise(int(SR * 0.2), rng), 600, 2500) * env_adsr(0.2, 0.05, 0.02, 0.3, 0.1) * 0.22
    parts.append((0.28, slide, 0.7))
    clack = sine_sweep(0.1, 300, 120, 0.6) * env_exp(0.1, 28) + bandpass(noise(int(SR * 0.1), rng), 700, 5000) * env_exp(0.1, 50) * 0.6
    parts.append((0.52, clack, 0.95))
    parts.append((0.7, click, 0.9))
    parts.append((0.78, click * 0.6, 0.5))
    mono("reload.wav", mix_to_len(parts, d), 0.8)

    # Hit marker / headshot
    ping = sine_sweep(0.09, 1900, 1500, 1.0) * env_exp(0.09, 42, 0.001) + sine_sweep(0.09, 2800, 2300, 1.0) * env_exp(0.09, 55, 0.001) * 0.45
    mono("hit.wav", ping, 0.65)
    hs = sine_sweep(0.2, 2600, 1750, 0.7) * env_exp(0.2, 20, 0.001) + sine_sweep(0.2, 3900, 2600, 0.7) * env_exp(0.2, 28, 0.001) * 0.5
    mono("headshot.wav", hs, 0.75)

    # Player hurt - low thud + filtered noise
    d = 0.35
    n = int(SR * d)
    thud = sine_sweep(d, 140, 55, 0.6) * env_exp(d, 10) * 1.2
    grit = bandpass(noise(n, rng), 250, 1400) * env_exp(d, 22) * 0.55
    mono("hurt.wav", thud + grit, 0.86)

    # Death - descending synth fall with reverb
    d = 0.8
    fall = sine_sweep(d, 520, 60, 0.65) * env_exp(d, 5.5, 0.003) * 0.9
    fall += saw(180, d) * env_exp(d, 8.0, 0.01) * 0.12
    mono("death.wav", add_reverb(fall, 0.1, 0.3, 3), 0.85)

    # Pickup - bright arpeggio up
    notes = [660, 880, 1320]
    parts = []
    for i, f in enumerate(notes):
        dur = 0.12
        tone = (np.sin(2 * math.pi * f * t_axis(dur)) + 0.3 * np.sin(2 * math.pi * f * 2 * t_axis(dur))) * env_exp(dur, 16, 0.004)
        parts.append((i * 0.055, tone, 0.6))
    mono("pickup.wav", mix_to_len(parts, 0.36), 0.72)

    # Weapon switch
    sw = bandpass(noise(int(SR * 0.12), rng), 800, 4000) * env_adsr(0.12, 0.01, 0.04, 0.25, 0.05) * 0.6 + sine_sweep(0.12, 420, 240, 0.7) * env_exp(0.12, 24) * 0.4
    mono("switch.wav", sw, 0.62)

    # Jump / land whoosh
    js = bandpass(noise(int(SR * 0.17), rng), 350, 1600) * env_adsr(0.17, 0.02, 0.05, 0.25, 0.08) * 0.5
    js += sine_sweep(0.17, 190, 330, 0.6) * env_adsr(0.17, 0.02, 0.04, 0.3, 0.08) * 0.35
    mono("jump.wav", js, 0.5)

    # Soft footstep
    fs_n = int(SR * 0.09)
    fs = lowpass(noise(fs_n, rng), 420) * env_exp(0.09, 38, 0.003) * 0.8
    mono("footstep.wav", fs, 0.34)

    # Flag taken / returned / captured
    parts = []
    for i, f in enumerate([440, 587, 740]):
        tone = (square(f, 0.16, 0.35) * 0.35 + np.sin(2 * math.pi * f * t_axis(0.16))) * env_exp(0.16, 12, 0.004)
        parts.append((i * 0.07, tone, 0.55))
    mono("flag_taken.wav", mix_to_len(parts, 0.4), 0.72)

    parts = []
    for i, f in enumerate([523.25, 659.25, 783.99, 1046.5]):
        dur = 0.42
        tone = (np.sin(2 * math.pi * f * t_axis(dur)) + 0.25 * np.sin(2 * math.pi * f * 2 * t_axis(dur))) * env_exp(dur, 5.5, 0.005)
        parts.append((i * 0.09, tone, 0.55))
    mono("flag_captured.wav", add_reverb(mix_to_len(parts, 1.1), 0.13, 0.3, 3), 0.84)

    # Zone captured
    d = 0.55
    zc = sine_sweep(d, 392, 784, 0.5) * env_adsr(d, 0.02, 0.1, 0.6, 0.2) * 0.5
    zc += square(392, d, 0.4) * env_adsr(d, 0.02, 0.08, 0.35, 0.2) * 0.14
    mono("point.wav", add_reverb(zc, 0.1, 0.3, 3), 0.74)

    # Wave start alarm
    d = 0.9
    alarm = np.zeros(int(SR * d))
    for i, start in enumerate((0.0, 0.3, 0.6)):
        f = 330 if i % 2 == 0 else 440
        seg = (square(f, 0.24, 0.5) * 0.28 + np.sin(2 * math.pi * f * t_axis(0.24)) * 0.7) * env_adsr(0.24, 0.01, 0.06, 0.5, 0.08)
        s = int(SR * start)
        alarm[s : s + len(seg)] += seg
    mono("wave.wav", add_reverb(alarm, 0.16, 0.35, 4), 0.8)

    # UI sounds
    click = sine_sweep(0.05, 1500, 1000, 0.7) * env_exp(0.05, 55, 0.001) + bandpass(noise(int(SR * 0.05), rng), 1200, 5000) * env_exp(0.05, 80, 0.001) * 0.25
    mono("ui_click.wav", click, 0.55)
    hover = sine_sweep(0.035, 1000, 1250, 0.8) * env_exp(0.035, 70, 0.001)
    mono("ui_hover.wav", hover, 0.3)
    back = sine_sweep(0.11, 780, 420, 0.8) * env_exp(0.11, 26, 0.001) + bandpass(noise(int(SR * 0.11), rng), 500, 2500) * env_exp(0.11, 45) * 0.15
    mono("ui_back.wav", back, 0.5)

    # Voice chat blip
    blip = sine_sweep(0.12, 720, 1080, 0.5) * env_adsr(0.12, 0.01, 0.04, 0.5, 0.05)
    mono("voice_on.wav", blip, 0.45)

    # Victory / defeat stingers
    parts = []
    for i, f in enumerate([392.0, 523.25, 659.25, 783.99, 1046.5, 1318.5]):
        dur = 0.65
        tone = (
            np.sin(2 * math.pi * f * t_axis(dur)) * 0.6
            + 0.3 * np.sin(2 * math.pi * f * 2 * t_axis(dur))
            + 0.18 * saw(f * 0.5, dur)
        ) * env_exp(dur, 3.6, 0.006)
        parts.append((i * 0.13, tone, 0.5))
    mono("victory.wav", add_reverb(mix_to_len(parts, 2.2), 0.17, 0.32, 4), 0.86)

    parts = []
    for i, f in enumerate([392.0, 349.23, 293.66, 220.0]):
        dur = 0.85
        tone = (
            np.sin(2 * math.pi * f * t_axis(dur)) * 0.6
            + 0.28 * np.sin(2 * math.pi * f * 0.5 * t_axis(dur))
            + 0.15 * saw(f, dur)
        ) * env_exp(dur, 3.2, 0.01)
        parts.append((i * 0.22, tone, 0.55))
    mono("defeat.wav", add_reverb(mix_to_len(parts, 2.3), 0.19, 0.34, 4), 0.84)

    # Energy shield / respawn
    resp = sine_sweep(0.55, 180, 900, 0.5) * env_adsr(0.55, 0.05, 0.1, 0.5, 0.25) * 0.5
    resp += sine_sweep(0.55, 360, 1800, 0.5) * env_adsr(0.55, 0.05, 0.1, 0.3, 0.25) * 0.2
    mono("respawn.wav", add_reverb(resp, 0.1, 0.3, 3), 0.62)

    # Explosion (death bursts / grenade style)
    d = 0.9
    n = int(SR * d)
    boom = sine_sweep(d, 130, 32, 0.45) * env_exp(d, 5.0, 0.002) * 1.25
    rumble = lowpass(noise(n, rng), 550) * env_exp(d, 6.0, 0.004) * 1.0
    crackle = highpass(noise(n, rng), 1600) * env_exp(d, 28.0, 0.001) * 0.5
    mono("explosion.wav", add_reverb(np.tanh((boom + rumble + crackle) * 1.3), 0.14, 0.32, 4), 0.9)


def synth_note(freq, dur, wave_type="sine", detune=0.0, attack=0.01, release=0.1, sustain=0.7):
    n = int(SR * dur)
    t = np.arange(n) / SR
    f = freq * (1.0 + detune)
    if wave_type == "sine":
        sig = np.sin(2 * math.pi * f * t)
    elif wave_type == "tri":
        sig = 2.0 * np.abs(2.0 * ((t * f) % 1.0) - 1.0) - 1.0
    elif wave_type == "saw":
        sig = 2.0 * ((t * f) % 1.0) - 1.0
    elif wave_type == "square":
        sig = np.where((t * f) % 1.0 < 0.5, 1.0, -1.0)
    else:
        sig = np.sin(2 * math.pi * f * t)
    env = env_adsr(dur, attack, min(0.12, dur * 0.3), sustain, min(release, dur * 0.5))
    return sig * env


def midi(note):
    return 440.0 * (2.0 ** ((note - 69) / 12.0))


def build_music(name, bpm, bars, style="battle"):
    """Simple looping synth track: Am - F - C - G with pads, bass, arp and drums."""
    beat = 60.0 / bpm
    dur = bars * 4 * beat
    n = int(SR * dur)
    left = np.zeros(n + SR)
    right = np.zeros(n + SR)
    rng = np.random.default_rng(7 if style == "battle" else 11)

    chord_roots = [45, 41, 48, 43]  # A2, F2, C3, G2
    chord_notes = [
        [57, 60, 64, 69],
        [53, 57, 60, 65],
        [48, 52, 55, 60],
        [55, 59, 62, 67],
    ]

    def add(sig, start_s, gain_l, gain_r):
        s = int(start_s * SR)
        if s >= n:
            return
        e = min(s + len(sig), n)
        left[s:e] += sig[: e - s] * gain_l
        right[s:e] += sig[: e - s] * gain_r

    bar_beats = 4
    for bar in range(bars):
        chord_idx = (bar // 1) % 4
        root = chord_roots[chord_idx]
        notes = chord_notes[chord_idx]
        bar_start = bar * bar_beats * beat

        # Pad chord, sustained across the bar
        pad_len = bar_beats * beat * 1.02
        for k, note in enumerate(notes):
            f = midi(note - 12)
            for det, pan in ((-0.004, 0.25), (0.004, 0.75)):
                sig = synth_note(f, pad_len, "saw", det, attack=0.6, release=0.7, sustain=0.55)
                sig = lowpass(sig, 900)
                add(sig, bar_start, (1 - pan) * 0.11, pan * 0.11)

        # Bass pulse - eighth notes
        for step in range(8):
            f = midi(root)
            if step in (3, 7):
                f *= 2
            dur = beat * 0.46
            sig = synth_note(f, dur, "square", 0.0, attack=0.004, release=0.05, sustain=0.5)
            sig = lowpass(sig, 420)
            add(sig, bar_start + step * beat * 0.5, 0.20, 0.20)

        # Arpeggio - sixteenth notes, ping-pong delay
        arp_notes = [notes[0], notes[1], notes[2], notes[3], notes[2], notes[1], notes[3] + 12, notes[2]]
        arp_gain = 0.075 if style == "battle" else 0.06
        for step in range(16):
            if style != "battle" and step % 2 == 1:
                continue
            note = arp_notes[step % len(arp_notes)] + 12
            f = midi(note)
            dur = beat * 0.22
            sig = synth_note(f, dur, "tri", 0.0, attack=0.004, release=0.08, sustain=0.35)
            pan = 0.25 + 0.5 * ((step % 4) / 3.0)
            t0 = bar_start + step * beat * 0.25
            add(sig, t0, (1 - pan) * arp_gain, pan * arp_gain)
            add(lowpass(sig, 2000), t0 + beat * 0.75, (1 - pan) * arp_gain * 0.35, pan * arp_gain * 0.35)

        # Drums
        for step in range(16):
            t0 = bar_start + step * beat * 0.25
            if style == "battle":
                if step in (0, 6, 8, 11):
                    kick = sine_sweep(0.22, 130, 42, 0.5) * env_exp(0.22, 16, 0.002)
                    add(kick, t0, 0.36, 0.36)
                if step in (4, 12):
                    snare = bandpass(noise(int(SR * 0.16), rng), 900, 5200) * env_exp(0.16, 26, 0.001)
                    add(snare, t0, 0.16, 0.16)
                    add(sine_sweep(0.12, 200, 140, 0.6) * env_exp(0.12, 30, 0.001), t0, 0.10, 0.10)
                if step % 2 == 0:
                    hat = highpass(noise(int(SR * 0.045), rng), 6500) * env_exp(0.045, 90, 0.001)
                    add(hat, t0, 0.055, 0.065)
            else:
                if step in (0, 10):
                    kick = sine_sweep(0.3, 90, 36, 0.6) * env_exp(0.3, 10, 0.004)
                    add(kick, t0, 0.28, 0.28)
                if step in (8,):
                    snare = bandpass(noise(int(SR * 0.22), rng), 700, 3000) * env_exp(0.22, 18, 0.002)
                    add(snare, t0, 0.07, 0.07)
                if step % 4 == 0:
                    hat = highpass(noise(int(SR * 0.03), rng), 7000) * env_exp(0.03, 100, 0.001)
                    add(hat, t0, 0.03, 0.04)

    # Lead motif every other bar (battle only)
    if style == "battle":
        motif = [(0, 69), (2, 72), (3, 76), (6, 74), (8, 72), (10, 69), (12, 67), (14, 69)]
        for phrase in range(0, bars, 2):
            bar_start = phrase * 4 * beat
            for eighth, note in motif:
                t0 = bar_start + eighth * beat * 0.5
                sig = synth_note(midi(note + 12), beat * 0.42, "tri", 0.003, attack=0.01, release=0.1, sustain=0.5)
                add(sig, t0, 0.07, 0.055)

    # Trim and wrap the reverb/delay tail back onto the start for a seamless loop
    tail = SR
    out_l = left[:n].copy()
    out_r = right[:n].copy()
    out_l[:tail] += left[n : n + tail] * 0.8
    out_r[:tail] += right[n : n + tail] * 0.8
    peak = max(np.max(np.abs(out_l)), np.max(np.abs(out_r)), 1e-6)
    out_l /= peak
    out_r /= peak
    # normalise to a sensible music level, then soft-clip
    out_l = np.tanh(out_l * 1.25) * 0.72
    out_r = np.tanh(out_r * 1.25) * 0.72
    write_wav(name, np.stack((out_l, out_r), axis=1))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    print("Generating CC0 sound effects...")
    make_sfx()
    print("Synthesizing looping music...")
    build_music("music_menu.wav", bpm=84, bars=8, style="menu")
    build_music("music_battle.wav", bpm=118, bars=8, style="battle")
    (OUT / "LICENSE.txt").write_text(
        "All audio files in this directory were procedurally synthesized for NEXUS STRIKE\n"
        "by tools/generate_audio.py and are released into the public domain under CC0 1.0.\n"
        "You may use, copy, modify and distribute them without restriction.\n"
        "https://creativecommons.org/publicdomain/zero/1.0/\n"
    )
    print("Done.")


if __name__ == "__main__":
    main()
