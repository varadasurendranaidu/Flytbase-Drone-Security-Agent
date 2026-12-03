"""Step 5: caption frames from a real video clip and save them in SQLite.

Install (CPU is enough):
    pip install opencv-python-headless transformers pillow
    pip install torch --index-url https://download.pytorch.org/whl/cpu

Usage:
    python vision_demo.py caption clip.mp4 --db vision_captions.db [--frames 4] [--clip-id ID] [--device cpu]
    python vision_demo.py list --db vision_captions.db [--clip-id ID]

The first captioning run downloads the BLIP base model from Hugging Face (about 1 GB).
"""
import argparse
import sqlite3
import sys
from pathlib import Path

try:
    import cv2
    from PIL import Image
except ImportError:
    sys.exit("Missing OpenCV/Pillow. Install with:  pip install opencv-python-headless pillow")

MODEL_NAME = "Salesforce/blip-image-captioning-base"


# ---------- storage ----------

def init_db(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS video_captions (
               clip_id      TEXT    NOT NULL,
               frame_index  INTEGER NOT NULL,   -- frame number inside the clip
               video_time_s REAL    NOT NULL,   -- seconds from the start of the clip
               caption      TEXT    NOT NULL,
               model_name   TEXT    NOT NULL,
               PRIMARY KEY (clip_id, frame_index, model_name)  -- blocks duplicate reruns
           )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_captions_time ON video_captions(clip_id, video_time_s)"
    )
    conn.commit()


def get_caption(conn, clip_id, frame_index, model_name):
    row = conn.execute(
        "SELECT caption FROM video_captions WHERE clip_id=? AND frame_index=? AND model_name=?",
        (clip_id, frame_index, model_name),
    ).fetchone()
    return row[0] if row else None


def save_caption(conn, clip_id, frame_index, time_s, caption, model_name):
    cur = conn.execute(
        "INSERT OR IGNORE INTO video_captions "
        "(clip_id, frame_index, video_time_s, caption, model_name) VALUES (?, ?, ?, ?, ?)",
        (clip_id, frame_index, round(time_s, 2), caption, model_name),
    )
    conn.commit()
    return cur.rowcount == 1


def list_captions(conn, clip_id=None):
    sql = ("SELECT clip_id, video_time_s, frame_index, model_name, caption FROM video_captions")
    args = ()
    if clip_id:
        sql += " WHERE clip_id = ?"
        args = (clip_id,)
    return conn.execute(sql + " ORDER BY clip_id, video_time_s, frame_index", args).fetchall()


# ---------- video sampling (OpenCV) ----------

def sample_frames(video_path, n):
    """Return n (frame_index, time_s, PIL.Image) tuples spread evenly across the clip."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"OpenCV could not open the video: {video_path}")
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        if total <= 0 or fps <= 0:
            raise ValueError("Could not read frame count / FPS from the video.")
        if total < n:
            raise ValueError(f"Video has only {total} frames; need at least {n}.")
        samples = []
        for i in range(n):
            idx = int((i + 0.5) * total / n)  # middle of each of n equal segments
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, bgr = cap.read()
            if not ok:
                raise ValueError(f"Could not read frame {idx} from the video.")
            image = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            samples.append((idx, idx / fps, image))
        return samples
    finally:
        cap.release()


# ---------- captioning (Hugging Face BLIP) ----------

class BlipCaptioner:
    model_name = MODEL_NAME

    def __init__(self, device="cpu"):
        try:
            import torch
            from transformers import BlipForConditionalGeneration, BlipProcessor
        except ImportError as e:
            raise RuntimeError(
                f"Captioning libraries are missing ({e}). Install with:\n"
                "  pip install transformers pillow\n"
                "  pip install torch --index-url https://download.pytorch.org/whl/cpu"
            ) from e
        if device == "cuda" and not torch.cuda.is_available():
            print("CUDA not available; using CPU instead.")
            device = "cpu"
        self._torch, self.device = torch, device
        self.processor = BlipProcessor.from_pretrained(MODEL_NAME)
        self.model = BlipForConditionalGeneration.from_pretrained(MODEL_NAME).to(device).eval()

    def caption(self, image):
        inputs = self.processor(images=image, return_tensors="pt").to(self.device)
        with self._torch.no_grad():
            ids = self.model.generate(**inputs, max_new_tokens=30)
        return self.processor.decode(ids[0], skip_special_tokens=True).strip()


# ---------- commands ----------

def run_caption(video, db_path, n, clip_id, device, captioner_factory=None, model_name=MODEL_NAME):
    if not Path(video).is_file():
        raise ValueError(f"Video file not found: {video}")
    clip_id = clip_id or Path(video).stem
    samples = sample_frames(video, n)

    conn = sqlite3.connect(db_path)
    init_db(conn)
    captioner = None
    inserted = skipped = 0
    print(f"Clip: {clip_id} | sampled {len(samples)} frames | database: {db_path}")
    for idx, t, image in samples:
        # Check the database first, so reruns skip model loading and inference entirely.
        existing = get_caption(conn, clip_id, idx, model_name)
        if existing is not None:
            skipped += 1
            caption, status = existing, "already saved"
        else:
            if captioner is None:
                factory = captioner_factory or (lambda: BlipCaptioner(device))
                captioner = factory()
            caption = captioner.caption(image)
            save_caption(conn, clip_id, idx, t, caption, model_name)
            inserted += 1
            status = "saved"
        print(f"  [t={t:6.2f} s] frame {idx:<6} ({status}) {caption}")
    print(f"Inserted {inserted} captions, skipped {skipped} duplicates")
    total = conn.execute("SELECT COUNT(*) FROM video_captions WHERE clip_id=?", (clip_id,)).fetchone()[0]
    print(f"Rows for clip '{clip_id}' in database: {total}")
    conn.close()


def run_list(db_path, clip_id):
    if not Path(db_path).is_file():
        raise ValueError(f"Database not found: {db_path}")
    conn = sqlite3.connect(db_path)
    init_db(conn)
    rows = list_captions(conn, clip_id)
    conn.close()
    print(f"Saved captions: {len(rows)}")
    for cid, t, idx, model, cap in rows:
        print(f"  {cid} | t={t:6.2f} s | frame {idx:<6} | {model} | {cap}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Caption video frames and store them in SQLite.")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("caption", help="sample frames, caption them, save to the database")
    c.add_argument("video", help="path to a local video file")
    c.add_argument("--db", default="vision_captions.db", help="SQLite database path")
    c.add_argument("--frames", type=int, default=4, choices=[3, 4, 5], help="frames to sample")
    c.add_argument("--clip-id", default=None, help="clip identifier (default: file name without extension)")
    c.add_argument("--device", default="cpu", choices=["cpu", "cuda"])

    l = sub.add_parser("list", help="list saved captions in timestamp order")
    l.add_argument("--db", default="vision_captions.db", help="SQLite database path")
    l.add_argument("--clip-id", default=None, help="only show this clip")

    args = p.parse_args(argv)
    try:
        if args.command == "caption":
            run_caption(args.video, args.db, args.frames, args.clip_id, args.device)
        else:
            run_list(args.db, args.clip_id)
    except (ValueError, RuntimeError) as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    main()
