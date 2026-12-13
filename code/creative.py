"""Turn an ad's local media into content blocks a vision model can read."""
import base64, math, subprocess, tempfile
from pathlib import Path
import data

def _img(path):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "a.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf",
                        "scale='min(768,iw)':-2", "-frames:v", "1", str(out)], check=True)
        return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(out.read_bytes()).decode()}}

def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                        "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())

def _stamp(t):
    return f"{int(t)//60:02d}:{t % 60:04.1f}"

def blocks(ad_id, window=None, max_frames=8):
    ad = data.ads().get(ad_id)
    if not ad:
        return [{"type": "text", "text": f"unknown ad {ad_id}"}]
    out = [{"type": "text", "text": str({k: ad[k] for k in ("ad_id", "brand", "ad_source", "ad_copy", "cta", "media_path")})}]
    if not ad["media_path"]:
        return out
    path = data.DATA / ad["media_path"]
    if not path.exists():
        return out + [{"type": "text", "text": "media file missing"}]
    if path.suffix.lower() in (".mp4", ".mov", ".webm"):
        length = duration(path)
        lo, hi = window or (0, length)
        lo, hi = max(0, lo), min(length, hi)
        n = min(max_frames, max(2, math.ceil(hi - lo)))
        out.append({"type": "text", "text": f"video length {length:.1f}s; frames from {lo:.1f}s to {hi:.1f}s; audio not analysed"})
        for k in range(n):
            t = min(lo + (hi - lo) * (k + .5) / n, max(0, length - .1))
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "f.jpg"
                subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path),
                                "-frames:v", "1", str(f)], check=True)
                out += [{"type": "text", "text": f"frame at {_stamp(t)}"}, _img(f)]
    else:
        # carousel cards are stored as -01, -02 ... next to the listed file
        stem = path.stem
        cards = sorted(path.parent.glob(stem[:-3] + "-[0-9][0-9]" + path.suffix)) if stem[-3:-2] == "-" else [path]
        for i, c in enumerate(cards[:max_frames], 1):
            out += [{"type": "text", "text": f"image {i} of {len(cards)}: {c.name}"}, _img(c)]
    return out
