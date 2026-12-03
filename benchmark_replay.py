"""Step 6: benchmark the frame replay and one indexed time-range query (standard library only).

Run:  python benchmark_replay.py

Replay timer  - starts just before main.replay_frames(conn, frames) and stops when it returns.
                Includes: sorting the frames by timestamp, 10,000 INSERT OR IGNORE statements,
                and the commit at the end of replay_frames.
                Excludes: frame generation, creating the database file, init_db, opening/closing
                the connection, the row-count check, and all printing.
Query timer   - one call to main.frames_in_range(...) on an already-populated database.
                Includes: running the parameterized BETWEEN query and fetching all rows.
                Excludes: opening the connection, the query-plan check, and printing.
No model inference or LangChain is involved.
"""
import os
import platform
import sqlite3
import statistics
import tempfile
import time

import main as app

N_FRAMES = 10_000
N_RUNS = 5
QUERY_START, QUERY_END = "10:00:00", "10:00:59"  # 1 frame per second -> expect 60 rows


def generate_frames(n):
    """n frames, unique IDs 1..n, one per second from 09:00:00 (valid HH:MM:SS)."""
    descriptions = [
        "Blue truck near the main gate", "Blue truck still near the main gate",
        "Main gate is empty", "Person near the main gate",
        "Person walking away from the main gate",
    ]
    base = 9 * 3600
    frames = []
    for i in range(n):
        secs = base + i
        assert secs < 24 * 3600, "timestamp would pass midnight"
        ts = f"{secs // 3600:02d}:{secs % 3600 // 60:02d}:{secs % 60:02d}"
        frames.append({"frame_id": i + 1, "timestamp": ts, "location": app.GATE,
                       "altitude_m": 25, "description": descriptions[i % len(descriptions)]})
    return frames


def fresh_db(tmp_dir, name):
    conn = sqlite3.connect(os.path.join(tmp_dir, name))
    app.init_db(conn)
    return conn


def time_one_replay(tmp_dir, run_number, frames):
    conn = fresh_db(tmp_dir, f"bench_{run_number}.db")
    start = time.perf_counter()
    inserted, skipped = app.replay_frames(conn, frames)      # <-- timed
    elapsed = time.perf_counter() - start
    rows = conn.execute("SELECT COUNT(*) FROM frames").fetchone()[0]  # check, untimed
    conn.close()
    if (inserted, skipped, rows) != (len(frames), 0, len(frames)):
        raise RuntimeError(f"unexpected replay result: {inserted=}, {skipped=}, {rows=}")
    return elapsed


def main():
    frames = generate_frames(N_FRAMES)
    assert len({f["frame_id"] for f in frames}) == N_FRAMES

    with tempfile.TemporaryDirectory() as tmp_dir:
        replay_times = [time_one_replay(tmp_dir, i + 1, frames) for i in range(N_RUNS)]

        # Separate query benchmark on a freshly replayed database (replay itself is untimed here).
        conn = fresh_db(tmp_dir, "bench_query.db")
        app.replay_frames(conn, frames)
        plan = conn.execute(
            "EXPLAIN QUERY PLAN SELECT frame_id, description, timestamp, location, altitude_m "
            "FROM frames WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp",  # same SQL as frames_in_range
            (QUERY_START, QUERY_END),
        ).fetchall()
        start = time.perf_counter()
        rows = app.frames_in_range(conn, QUERY_START, QUERY_END)  # <-- timed
        query_elapsed = time.perf_counter() - start
        conn.close()

    median = statistics.median(replay_times)
    print(f"Benchmark: replay of {N_FRAMES:,} simulated frames, {N_RUNS} runs, fresh temporary database each run")
    print(f"Environment: Python {platform.python_version()}, SQLite {sqlite3.sqlite_version}, {platform.platform()}")
    print("Replay times (s): " + ", ".join(f"{t:.4f}" for t in replay_times))
    print(f"Median replay time: {median:.4f} s")
    print(f"Throughput at median: {N_FRAMES / median:,.0f} frames/s")
    print("  Replay timer includes: sorting, 10,000 INSERT OR IGNORE statements, final commit.")
    print("  Replay timer excludes: frame generation, DB creation/init_db, connection open/close, row-count check, printing.")
    print(f"Range query {QUERY_START}-{QUERY_END} (inclusive): {len(rows)} rows in {query_elapsed * 1000:.3f} ms (single run)")
    print(f"  Query plan: {plan[0][3]}")
    print("  Query timer includes: the parameterized BETWEEN query and fetching all rows.")
    print("  Query timer excludes: connection open, query-plan check, printing.")


if __name__ == "__main__":
    main()
