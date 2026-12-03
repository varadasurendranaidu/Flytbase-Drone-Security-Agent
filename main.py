"""Step 3: 12 simulated frames, truck-visit counting, and a loitering alert stored in SQLite."""
import sqlite3
import sys

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else "drone_frames.db"
TZ_LABEL = "IST"  # Stored times are IST; the label is added only for display.
GATE = "Main gate"
LOITER_THRESHOLD_S = 30
DEPARTURE_WORDS = ("away", "leaves", "leaving", "left")  # a person who is departing

# Simulated input. Timestamps are zero-padded 24h "HH:MM:SS" so text order == time order.
FRAMES = [
    {"frame_id": 1, "timestamp": "09:00:00", "location": GATE, "altitude_m": 25,
     "description": "Blue truck near the main gate"},
    {"frame_id": 2, "timestamp": "09:00:10", "location": GATE, "altitude_m": 25,
     "description": "Blue truck still near the main gate"},
    {"frame_id": 3, "timestamp": "09:00:20", "location": GATE, "altitude_m": 25,
     "description": "Main gate is empty"},
    {"frame_id": 4, "timestamp": "09:00:30", "location": GATE, "altitude_m": 25,
     "description": "Person near the main gate"},
    {"frame_id": 5, "timestamp": "09:00:40", "location": GATE, "altitude_m": 25,
     "description": "Person walking away from the main gate"},
    {"frame_id": 6, "timestamp": "09:00:50", "location": "Courtyard", "altitude_m": 25,
     "description": "Courtyard is empty"},
    {"frame_id": 7, "timestamp": "09:01:00", "location": GATE, "altitude_m": 25,
     "description": "Blue truck returns to the main gate"},
    {"frame_id": 8, "timestamp": "09:01:10", "location": GATE, "altitude_m": 25,
     "description": "Person stays near the main gate"},
    {"frame_id": 9, "timestamp": "09:01:25", "location": GATE, "altitude_m": 25,
     "description": "Person stays near the main gate"},
    {"frame_id": 10, "timestamp": "09:01:40", "location": GATE, "altitude_m": 25,
     "description": "Person stays near the main gate"},
    {"frame_id": 11, "timestamp": "09:01:50", "location": GATE, "altitude_m": 25,
     "description": "Person walks away from the main gate"},
    {"frame_id": 12, "timestamp": "09:02:00", "location": GATE, "altitude_m": 25,
     "description": "Main gate is empty"},
]


# ---------- storage ----------

def init_db(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS frames (
               frame_id    INTEGER PRIMARY KEY,   -- blocks duplicate frames
               description TEXT NOT NULL,
               timestamp   TEXT NOT NULL,         -- "HH:MM:SS", IST
               location    TEXT NOT NULL,
               altitude_m  REAL NOT NULL
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_frames_timestamp ON frames(timestamp)")
    # Step 3 addition: alerts table. UNIQUE(alert_type, stay_start_frame_id) allows
    # at most one alert of a type per continuous stay, so reruns cannot duplicate it.
    conn.execute(
        """CREATE TABLE IF NOT EXISTS alerts (
               alert_id            INTEGER PRIMARY KEY AUTOINCREMENT,
               alert_type          TEXT NOT NULL,
               timestamp           TEXT NOT NULL,   -- when the threshold was reached
               location            TEXT NOT NULL,
               duration_s          INTEGER NOT NULL,
               evidence_frames     TEXT NOT NULL,   -- e.g. "8,9,10"
               stay_start_frame_id INTEGER NOT NULL,
               UNIQUE (alert_type, stay_start_frame_id)
           )"""
    )
    # Migrate Step 1 rows: "09:00:00 IST" -> "09:00:00" so range comparisons work.
    conn.execute(
        "UPDATE frames SET timestamp = TRIM(REPLACE(timestamp, ' IST', '')) "
        "WHERE timestamp LIKE '% IST'"
    )
    conn.commit()


def insert_frame(conn, f):
    """Insert a frame; return True if inserted, False if its frame_id already exists."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO frames (frame_id, description, timestamp, location, altitude_m) "
        "VALUES (?, ?, ?, ?, ?)",
        (f["frame_id"], f["description"], f["timestamp"], f["location"], f["altitude_m"]),
    )
    return cur.rowcount == 1


def replay_frames(conn, frames):
    """Insert frames in timestamp order; return (inserted, skipped)."""
    inserted = skipped = 0
    for f in sorted(frames, key=lambda x: x["timestamp"]):
        if insert_frame(conn, f):
            inserted += 1
        else:
            skipped += 1
    conn.commit()
    return inserted, skipped


def store_alert(conn, a):
    """Save an alert; return True if new, False if this stay already has one."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO alerts "
        "(alert_type, timestamp, location, duration_s, evidence_frames, stay_start_frame_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (a["alert_type"], a["timestamp"], a["location"], a["duration_s"],
         a["evidence_frames"], a["stay_start_frame_id"]),
    )
    conn.commit()
    return cur.rowcount == 1


# ---------- queries (unchanged from Step 2) ----------

def search_frames(conn, keyword):
    return conn.execute(
        "SELECT frame_id, description, timestamp, location, altitude_m "
        "FROM frames WHERE description LIKE ? COLLATE NOCASE ORDER BY timestamp",
        (f"%{keyword}%",),
    ).fetchall()


def frames_in_range(conn, start, end):
    """Inclusive range: BETWEEN matches both boundaries and can use idx_frames_timestamp."""
    return conn.execute(
        "SELECT frame_id, description, timestamp, location, altitude_m "
        "FROM frames WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp",
        (start, end),
    ).fetchall()


def load_frames_in_order(conn):
    cur = conn.execute(
        "SELECT frame_id, description, timestamp, location, altitude_m "
        "FROM frames ORDER BY timestamp, frame_id"
    )
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


# ---------- rules (pure functions over a time-ordered list of frame dicts) ----------

def to_seconds(ts):
    h, m, s = (int(x) for x in ts.split(":"))
    return h * 3600 + m * 60 + s


def truck_present(f):
    return f["location"] == GATE and "truck" in f["description"].lower()


def person_present(f):
    """A person who is at the gate and not leaving. 'walking away' is a departure."""
    d = f["description"].lower()
    return (f["location"] == GATE and "person" in d
            and not any(w in d for w in DEPARTURE_WORDS))


def count_truck_visits(frames):
    """Consecutive truck frames form one visit; any frame without the truck ends it."""
    visits, current = [], []
    for f in frames:
        if truck_present(f):
            current.append(f)
        elif current:
            visits.append(current)
            current = []
    if current:
        visits.append(current)
    return visits


def detect_loitering(frames, threshold_s=LOITER_THRESHOLD_S):
    """One alert per continuous stay once the person has been present >= threshold_s."""
    alerts, stay = [], None
    for f in frames:
        if not person_present(f):
            stay = None  # departure, empty gate, or different location ends the stay
            continue
        t = to_seconds(f["timestamp"])
        if stay is None:
            stay = {"start": t, "start_id": f["frame_id"], "ids": [], "alerted": False}
        stay["ids"].append(f["frame_id"])
        duration = t - stay["start"]
        if duration >= threshold_s and not stay["alerted"]:
            stay["alerted"] = True
            alerts.append({
                "alert_type": "loitering",
                "timestamp": f["timestamp"],
                "location": f["location"],
                "duration_s": duration,
                "evidence_frames": ",".join(str(i) for i in stay["ids"]),
                "stay_start_frame_id": stay["start_id"],
            })
    return alerts


# ---------- output ----------

def print_rows(rows):
    for frame_id, desc, ts, loc, alt in rows:
        print(f"  Frame {frame_id} | {ts} {TZ_LABEL} | {loc} | Altitude: {alt:g} m | {desc}")


def main():
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    inserted, skipped = replay_frames(conn, FRAMES)
    print(f"Inserted {inserted} frames, skipped {skipped} duplicates")

    rows = search_frames(conn, "truck")
    print(f"Matches for 'truck': {len(rows)}")
    print_rows(rows)

    start, end = "09:00:20", "09:00:30"
    rows = frames_in_range(conn, start, end)
    print(f"Frames from {start} to {end} {TZ_LABEL}: {len(rows)}")
    print_rows(rows)

    frames = load_frames_in_order(conn)

    visits = count_truck_visits(frames)
    sightings = sum(len(v) for v in visits)
    print(f"Truck visits: {len(visits)} ({sightings} sightings)")
    for i, v in enumerate(visits, 1):
        ids = ", ".join(str(f["frame_id"]) for f in v)
        print(f"  Visit {i}: frames {ids} | {v[0]['timestamp']}-{v[-1]['timestamp']} {TZ_LABEL}")

    new = dup = 0
    for a in detect_loitering(frames):
        if store_alert(conn, a):
            new += 1
            print(f"ALERT [{a['alert_type']}] Person loitering at {a['location']}, "
                  f"{a['timestamp']} {TZ_LABEL} | {a['duration_s']} s | "
                  f"frames {a['evidence_frames']}")
        else:
            dup += 1
    print(f"Loitering alerts: {new} new, {dup} already stored")
    total = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
    print(f"Alerts in database: {total}")
    conn.close()


if __name__ == "__main__":
    main()
