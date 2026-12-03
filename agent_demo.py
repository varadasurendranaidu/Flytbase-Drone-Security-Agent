"""Step 4: Read-only LangChain tool + Q&A demo over the database built by main.py.

Dependency (required):   pip install langchain-core
Optional (model mode):   pip install langchain-anthropic   and set ANTHROPIC_API_KEY

Usage:
    python main.py test.db          # build / populate the database first
    python agent_demo.py test.db    # run the Q&A demo (never writes to the database)
"""
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Literal, Optional

try:
    from langchain_core.tools import tool
except ImportError:
    sys.exit("LangChain is not installed. Install it with:  pip install langchain-core")

import main as step3  # reuse load_frames_in_order, count_truck_visits, TZ_LABEL, GATE

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else "drone_frames.db"
IST = step3.TZ_LABEL

QUESTIONS = [
    "How many times did the blue truck visit the main gate?",
    "Did anyone loiter near the main gate?",
    "Which frames support that alert?",
    "What should the operator check next?",
]


# ---------- read-only lookup (plain function, wrapped as a LangChain tool below) ----------

def open_readonly(db_path):
    """Open SQLite in read-only mode: any write attempt raises an error."""
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def lookup(db_path, kind, alert_id=None):
    if not Path(db_path).exists():
        return {"status": "error", "message": f"Database not found: {db_path}. Run main.py first."}
    try:
        conn = open_readonly(db_path)
    except sqlite3.OperationalError as e:
        return {"status": "error", "message": f"Could not open database read-only: {e}"}
    try:
        try:
            frames = step3.load_frames_in_order(conn)
        except sqlite3.OperationalError:
            return {"status": "no_data", "message": "The database has no frames table. Run main.py first."}
        if not frames:
            return {"status": "no_data", "message": "The database contains no frames yet. Run main.py first."}

        if kind == "truck_visits":
            visits = step3.count_truck_visits(frames)
            return {
                "status": "ok",
                "visit_count": len(visits),
                "sighting_count": sum(len(v) for v in visits),
                "visits": [
                    {"visit_number": i,
                     "location": v[0]["location"],
                     "start": v[0]["timestamp"],
                     "end": v[-1]["timestamp"],
                     "frame_ids": [f["frame_id"] for f in v]}
                    for i, v in enumerate(visits, 1)
                ],
            }

        if kind == "loitering_alerts":
            try:
                rows = conn.execute(
                    "SELECT alert_id, timestamp, location, duration_s, evidence_frames "
                    "FROM alerts ORDER BY timestamp, alert_id"
                ).fetchall()
            except sqlite3.OperationalError:
                return {"status": "no_data", "message": "The database has no alerts table. Run Step 3's main.py first."}
            alerts = [
                {"alert_id": a, "timestamp": ts, "location": loc, "duration_s": dur,
                 "evidence_frame_ids": [int(x) for x in ev.split(",")]}
                for a, ts, loc, dur, ev in rows
            ]
            if alert_id is not None:
                alerts = [a for a in alerts if a["alert_id"] == alert_id]
                if not alerts:
                    return {"status": "not_found", "message": f"No alert with id {alert_id} is stored."}
                by_id = {f["frame_id"]: f for f in frames}
                for a in alerts:  # attach the supporting frames' details
                    a["evidence_frames"] = [
                        {"frame_id": i, "timestamp": by_id[i]["timestamp"],
                         "location": by_id[i]["location"], "description": by_id[i]["description"]}
                        for i in a["evidence_frame_ids"] if i in by_id
                    ]
            return {"status": "ok", "alert_count": len(alerts), "alerts": alerts}

        return {"status": "error", "message": f"Unknown lookup kind: {kind}"}
    finally:
        conn.close()


def make_lookup_tool(db_path):
    @tool
    def security_lookup(kind: Literal["truck_visits", "loitering_alerts"],
                        alert_id: Optional[int] = None) -> dict:
        """Read-only lookup of drone security data stored in SQLite.
        kind='truck_visits' returns truck visit and sighting counts with frame IDs.
        kind='loitering_alerts' returns stored loitering alerts (time, location, duration,
        evidence frame IDs). Pass alert_id to get one alert plus its supporting frames."""
        return lookup(db_path, kind, alert_id)
    return security_lookup


# ---------- answers written from tool output ----------

def render_visits(r):
    if r["status"] != "ok":
        return r["message"]
    if r["visit_count"] == 0:
        return "No truck sightings are stored."
    ids = ", ".join(str(i) for v in r["visits"] for i in v["frame_ids"])
    text = (f"The truck visited the main gate {r['visit_count']} times across "
            f"{r['sighting_count']} sightings (supporting frames {ids}).")
    for v in r["visits"]:
        fr = ", ".join(str(i) for i in v["frame_ids"])
        text += f"\n    Visit {v['visit_number']}: frames {fr} | {v['start']}-{v['end']} {IST} | {v['location']}"
    return text


def render_alert_list(r, session):
    if r["status"] != "ok":
        return r["message"]
    if r["alert_count"] == 0:
        return "No. No loitering alerts are stored."
    a = r["alerts"][-1]  # most recent alert becomes the one under discussion
    session["selected_alert_id"] = a["alert_id"]
    return (f"Yes. Alert #{a['alert_id']}: person loitering at {a['location']} at "
            f"{a['timestamp']} {IST} for {a['duration_s']} seconds.")


def render_evidence(r):
    if r["status"] != "ok":
        return r["message"]
    a = r["alerts"][0]
    ids = ", ".join(str(i) for i in a["evidence_frame_ids"])
    text = f"Alert #{a['alert_id']} is supported by frames {ids}."
    for f in a["evidence_frames"]:
        text += f"\n    Frame {f['frame_id']} | {f['timestamp']} {IST} | {f['location']} | {f['description']}"
    return text


def render_recommendation(r):
    if r["status"] != "ok":
        return r["message"]
    a = r["alerts"][0]
    f = a["evidence_frames"]
    ids = ", ".join(str(x["frame_id"]) for x in f)
    return (f"Recommendation: review frames {ids} ({f[0]['timestamp']}-{f[-1]['timestamp']} {IST}, "
            f"{a['location']}) to confirm who the person is and whether their presence was expected.")


# ---------- Mode A: Python-selected tool calls (no API key needed) ----------

def run_python_selected(lookup_tool):
    session = {"selected_alert_id": None}

    def call(args):
        print(f"    tool call: security_lookup({json.dumps(args)})")
        return lookup_tool.invoke(args)

    print(f"Q1: {QUESTIONS[0]}")
    print("A1:", render_visits(call({"kind": "truck_visits"})))

    print(f"\nQ2: {QUESTIONS[1]}")
    print("A2:", render_alert_list(call({"kind": "loitering_alerts"}), session))

    sel = session["selected_alert_id"]
    print(f"\nQ3: {QUESTIONS[2]}   [session: selected alert = {sel}]")
    if sel is None:
        print("A3: No alert is selected in this session.")
        print(f"\nQ4: {QUESTIONS[3]}")
        print("A4: Nothing to check: no alert was found.")
        return
    evidence = call({"kind": "loitering_alerts", "alert_id": sel})
    print("A3:", render_evidence(evidence))

    print(f"\nQ4: {QUESTIONS[3]}   [session: selected alert = {sel}]")
    print("A4:", render_recommendation(call({"kind": "loitering_alerts", "alert_id": sel})))


# ---------- Mode B: model-driven tool calls (only if a key is already available) ----------

def model_mode_available():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False, "no ANTHROPIC_API_KEY in the environment"
    try:
        import langchain_anthropic  # noqa: F401
    except ImportError:
        return False, "langchain-anthropic is not installed (pip install langchain-anthropic)"
    return True, ""


def run_model_driven(lookup_tool):
    from langchain_anthropic import ChatAnthropic
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

    llm = ChatAnthropic(model=os.environ.get("AGENT_MODEL", "claude-sonnet-5-5"),
                        temperature=0).bind_tools([lookup_tool])
    messages = [SystemMessage(
        "You are a drone security analyst assistant. Answer only from security_lookup results. "
        "Times are IST. Start any suggestion for the operator with 'Recommendation:'. "
        "The conversation is one session: 'that alert' means the alert from your previous answer.")]
    total_calls = 0
    for q in QUESTIONS:
        print(f"Q: {q}")
        messages.append(HumanMessage(q))
        calls_for_q = 0
        for _ in range(4):
            ai = llm.invoke(messages)
            messages.append(ai)
            if not ai.tool_calls:
                break
            for c in ai.tool_calls:
                calls_for_q += 1
                print(f"    model tool call: {c['name']}({json.dumps(c['args'])})")
                messages.append(ToolMessage(content=json.dumps(lookup_tool.invoke(c["args"])),
                                            tool_call_id=c["id"]))
        text = ai.content if isinstance(ai.content, str) else " ".join(
            b.get("text", "") for b in ai.content if isinstance(b, dict))
        print(f"A: {text}\n")
        total_calls += calls_for_q
    print(f"Model-driven check: {total_calls} tool calls made by the model "
          f"({'OK' if total_calls >= 3 else 'FEWER THAN EXPECTED'})")


# ---------- main ----------

def sha256_file(path):
    p = Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "missing"


def main():
    before = sha256_file(DB_PATH)
    lookup_tool = make_lookup_tool(DB_PATH)
    print(f"Database: {DB_PATH}")
    print(f"SHA-256 before: {before}")
    print(f"LangChain tool: {type(lookup_tool).__module__}.{type(lookup_tool).__name__}\n")

    print("=== Mode: Python-selected tool calls ===")
    run_python_selected(lookup_tool)

    ok, reason = model_mode_available()
    print()
    if ok:
        print("=== Mode: model-driven tool calls ===")
        try:
            run_model_driven(lookup_tool)
        except Exception as e:  # report honestly instead of hiding a failure
            print(f"Model-driven mode FAILED: {type(e).__name__}: {e}")
    else:
        print(f"Model-driven mode: NOT RUN ({reason})")

    after = sha256_file(DB_PATH)
    print(f"\nSHA-256 after:  {after}")
    print(f"Database unchanged: {before == after}")


if __name__ == "__main__":
    main()
