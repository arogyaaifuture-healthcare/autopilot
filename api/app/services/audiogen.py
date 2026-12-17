"""Music and sound effects we synthesise ourselves with FFmpeg: no licensing questions. Frequencies are chosen so every tone completes a
whole number of cycles in 40 s, which makes the loop seamless."""
from pathlib import Path

from . import video as V

LOOP = 40
MOODS = {  # chord tones (Hz), optional pulse (Hz tone, tremolo rate)
    "calm": ([220.0, 261.625, 329.625, 440.0], None),
    "uplift": ([261.625, 329.625, 392.0, 523.25], (130.8125, 2.0)),
    "dark": ([146.825, 174.625, 220.0, 293.675], None),
}


async def make_music(mood: str, out: Path) -> Path:
    if out.exists():
        return out
    tones, pulse = MOODS[mood]
    out.parent.mkdir(parents=True, exist_ok=True)
    args, labels = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"], ""
    for i, f in enumerate(tones):
        args += ["-f", "lavfi", "-i", f"sine=f={f}:d={LOOP}:r=44100"]
        labels += f"[{i}]"
    n = len(tones)
    fc = f"{labels}amix=inputs={n}:normalize=0,volume=0.20,tremolo=f=0.1:d=0.35,lowpass=f=1800[pad]"
    if pulse:
        args += ["-f", "lavfi", "-i", f"sine=f={pulse[0]}:d={LOOP}:r=44100"]
        fc += f";[{n}]tremolo=f={pulse[1]}:d=1.0,volume=0.25[pl];[pad][pl]amix=inputs=2:normalize=0[mix]"
    else:
        fc += ";[pad]anull[mix]"
    tmp = out.with_suffix(".part.mp3")
    await V.run(*args, "-filter_complex", fc, "-map", "[mix]", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "128k", str(tmp))
    tmp.rename(out)
    return out


async def make_whoosh(out: Path) -> Path:
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp3")
    await V.run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "anoisesrc=d=0.7:c=pink:a=0.5:r=44100",
                "-af", "highpass=f=250,lowpass=f=3500,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.35,volume=0.5", "-ac", "2",
                "-c:a", "libmp3lame", "-b:a", "128k", str(tmp))
    tmp.rename(out)
    return out
