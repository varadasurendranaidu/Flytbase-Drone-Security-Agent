"""Step 6: unit tests for the 12-frame main-gate replay (standard library only).

Run:  python -m unittest test_replay -v
Each test uses its own temporary SQLite database, deleted afterwards.
"""
import os
import sqlite3
import tempfile
import unittest

import main as app


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = os.path.join(tmp.name, "test.db")
        self.conn = sqlite3.connect(self.db_path)
        self.addCleanup(self.conn.close)  # runs before tmp.cleanup (LIFO)
        app.init_db(self.conn)

    def run_pipeline(self):
        """Replay frames, then run the loitering rule and store alerts, as main() does."""
        inserted, skipped = app.replay_frames(self.conn, app.FRAMES)
        new_alerts = 0
        for alert in app.detect_loitering(app.load_frames_in_order(self.conn)):
            if app.store_alert(self.conn, alert):
                new_alerts += 1
        return inserted, skipped, new_alerts

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    # 1
    def test_replay_twice_leaves_12_frames_and_one_alert(self):
        self.assertEqual(self.run_pipeline(), (12, 0, 1))   # first run
        self.assertEqual(self.run_pipeline(), (0, 12, 0))   # second run adds nothing
        self.assertEqual(self.count("frames"), 12)
        self.assertEqual(self.count("alerts"), 1)

    # 2
    def test_truck_search_returns_frames_1_2_7(self):
        self.run_pipeline()
        ids = [row[0] for row in app.search_frames(self.conn, "truck")]
        self.assertEqual(ids, [1, 2, 7])

    # 3
    def test_inclusive_time_range_returns_frames_3_and_4(self):
        self.run_pipeline()
        rows = app.frames_in_range(self.conn, "09:00:20", "09:00:30")
        self.assertEqual([r[0] for r in rows], [3, 4])
        self.assertEqual([r[2] for r in rows], ["09:00:20", "09:00:30"])  # both boundaries

    # 4
    def test_three_truck_sightings_count_as_two_visits(self):
        self.run_pipeline()
        visits = app.count_truck_visits(app.load_frames_in_order(self.conn))
        self.assertEqual([[f["frame_id"] for f in v] for v in visits], [[1, 2], [7]])
        self.assertEqual(sum(len(v) for v in visits), 3)

    # 5
    def test_short_pass_through_frames_4_and_5_produces_no_alert(self):
        self.run_pipeline()
        frames = app.load_frames_in_order(self.conn)
        self.assertEqual(app.detect_loitering([f for f in frames if f["frame_id"] <= 6]), [])
        self.assertEqual(app.detect_loitering([f for f in frames if f["frame_id"] in (4, 5)]), [])
        # and no stored alert uses frame 4 or 5 as evidence
        for (evidence,) in self.conn.execute("SELECT evidence_frames FROM alerts"):
            self.assertFalse({4, 5} & {int(x) for x in evidence.split(",")})

    # 6
    def test_longer_stay_produces_exactly_one_alert_with_expected_details(self):
        self.run_pipeline()
        rows = self.conn.execute(
            "SELECT alert_type, timestamp, location, duration_s, evidence_frames FROM alerts"
        ).fetchall()
        self.assertEqual(rows, [("loitering", "09:01:40", "Main gate", 30, "8,9,10")])
        self.assertEqual(app.TZ_LABEL, "IST")  # stored times are displayed as IST


if __name__ == "__main__":
    unittest.main()
