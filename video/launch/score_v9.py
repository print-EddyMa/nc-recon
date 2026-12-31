"""The sound for the 30 second film: `python video/launch/score_v9.py` (pipeline venv).

One unbroken take of "Readers! Do You Read?" by Chris Zabriskie (album Reappear, CC BY 4.0), from the
phrase at 198.36 s, whose quiet half breaks open 6.00 s later: the cut into the app. The picture was cut to
its 0.375 s pulse. A few CC0 effects sit under it. Writes build/ncrecon_film_30.mp4.
"""
from __future__ import annotations

import os
import subprocess
import sys

import numpy as np
from scipy.io import wavfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from score import SR, lp  # noqa: E402
from score_v5 import put, sample  # noqa: E402

BUILD = os.path.join(HERE, "build")
TRACK = os.path.join(HERE, "assets", "v7", "music", "Chris_Zabriskie_-_Reappear_-_02_Readers!_Do_You_Read-.mp3")
START, DUR = 198.36, 29.25
N = int(DUR * SR)


def main() -> None:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{START - 0.02}", "-t", f"{DUR + 1}", "-i", TRACK, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    m = np.frombuffer(raw, "float32").reshape(-1, 2)[:N].astype("float64").copy()
    m -= np.stack([lp(c, 110) for c in m.T], axis=1) * 0.35              # phones and laptops: a little less of the bottom
    m[: int(0.02 * SR)] *= np.linspace(0, 1, int(0.02 * SR))[:, None]
    fx = np.zeros((N, 2))
    hit = lambda n, t, g, **kw: put(fx, sample(n, kw.get("dur"), kw.get("pitch", 1.0), kw.get("fade", 0.05), kw.get("start", 0.0)), t, g)  # noqa: E731
    hit("wind_1", 0.0, 0.16, dur=6.0, fade=1.0)
    hit("thunder_0", 3.6, 0.30, dur=2.6, fade=1.2)
    hit("impact_1", 6.0, 0.42, dur=2.0, fade=1.4)
    for t in (9.0, 12.0, 15.0, 18.0, 19.5, 21.75, 22.5, 23.25, 24.0):
        hit("whoosh_0", t - 0.12, 0.10, dur=0.9, fade=0.5)
    for a, n, step in ((9.0, 6, 0.07), (10.125, 10, 0.05), (11.25, 9, 0.05)):   # one key per letter on screen
        for i in range(n):
            hit("typewriter_0", a + (i + 1) * step, 0.13, dur=0.06, pitch=1.15 + 0.07 * (i % 3), fade=0.02)
    hit("shutter_0", 14.25, 0.34, dur=0.12, fade=0.03)
    for t in (19.875, 20.25, 20.625, 21.0):
        hit("shutter_1", t, 0.14, dur=0.07, fade=0.02)
    hit("impact_1", 25.5, 0.34, dur=2.4, fade=1.7)
    x = m + fx
    n = int(1.7 * SR)
    x[-n:] *= np.linspace(1, 0, n)[:, None] ** 1.5
    tmp, wav = os.path.join(BUILD, "mix_v9_raw.wav"), os.path.join(BUILD, "mix_v9.wav")
    wavfile.write(tmp, SR, x.astype("float32"))
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", tmp, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    lufs = float(log.rsplit("I:", 1)[1].split("LUFS")[0])
    y = 0.86 * np.tanh(x * 10 ** ((-14.5 - lufs) / 20) / 0.86)
    wavfile.write(wav, SR, y.astype("float32"))
    print(f"measured {lufs:.1f} LUFS, mixed to about -14.5")
    if "--mix-only" in sys.argv:
        return
    out = os.path.join(BUILD, "ncrecon_film_30.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(BUILD, "picture_v9.mp4"), "-i", wav, "-c:v", "libx264", "-preset", "slow", "-crf", "23",
                    "-maxrate", "5M", "-bufsize", "10M", "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac", "-b:a", "192k", "-t", f"{DUR}", "-movflags", "+faststart", out], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
