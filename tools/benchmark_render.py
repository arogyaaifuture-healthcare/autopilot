"""Measures how long a finished video takes to render on THIS machine (voice and stock downloads excluded: those are network time).
  python3 tools/benchmark_render.py --minutes 2 --resolution 1080 --style cinematic
Prints wall time, speed factor (video seconds produced per second of rendering), and a projection for a 10-minute video."""
import argparse, asyncio, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
from app.services import video as V  # noqa: E402
from app.services.assemble import assemble  # noqa: E402


async def main(a):
    scene_s, n = 12.0, max(1, int(a.minutes * 60 / 12))
    scenes = [{"n": i + 1, "section": f"Part {i // 4 + 1}", "narration": "यह एक परीक्षण वाक्य है। हम वीडियो बनाने की गति नापते हैं। " * 2, "visual_hint": "city"} for i in range(n)]
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        clip = tmp / "c.mp4"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:d=15:r=30", "-pix_fmt", "yuv420p", str(clip))
        audio = tmp / "a.mp3"
        await V.run("ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=220:duration={scene_s - 0.35}", str(audio))
        async def voice(i, sc, p, nx): return audio.read_bytes(), None
        async def clipfn(i, sc, w, h, portrait): return (clip, None, "video", "pexels_video") if i % 4 else None   # 3 of 4 scenes use stock footage
        async def prog(p): pass
        t0 = time.time()
        out = await assemble(tmp / "o", "hi", scenes, a.format, a.resolution, voice, clipfn, None, prog, style=a.style, title="Benchmark")
        dt = time.time() - t0
    vid = out["duration"]
    print(f"cpus={os.cpu_count()}  {a.resolution}p {a.format} {a.style}: {vid:.0f}s of video rendered in {dt:.0f}s  -> speed {vid / dt:.2f}x real-time")
    print(f"projection for 10 min on this machine: about {600 / (vid / dt) / 60:.1f} minutes of rendering (voice + downloads run in parallel and are not included)")

p = argparse.ArgumentParser()
p.add_argument("--minutes", type=float, default=2); p.add_argument("--resolution", type=int, default=1080)
p.add_argument("--format", default="landscape"); p.add_argument("--style", default="cinematic")
asyncio.run(main(p.parse_args()))
