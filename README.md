# FlytBase Drone Security Analyst Agent (prototype)

A prototype for a docked drone that watches a fixed property. It stores per-frame descriptions with
telemetry, logs vehicle visits, raises a loitering alert, and answers operator questions from the stored
data. The main-gate demo uses **12 simulated frames** (text descriptions plus telemetry), as the
assignment allows. A separate demo captions frames from a real video clip with a Hugging Face model.

## Verification status (read this first)

| Component | Status |
|---|---|
| Frame replay, SQLite storage, "truck" search, time-range query (`main.py`) | **Executed and verified** |
| Truck-visit counting and loitering alert (`main.py`) | **Executed and verified** |
| 6 unit tests (`test_replay.py`) and benchmark (`benchmark_replay.py`) | **Executed and passing** (numbers below) |
| Step 4 agent Q&A (`agent_demo.py`) | Q&A logic checked with a **stand-in** for the LangChain tool, not real LangChain |
| Real LangChain execution of `security_lookup` | **Pending** |
| Model-driven tool calling (`agent_demo.py`, needs `ANTHROPIC_API_KEY`) | **Pending** (code written, never run) |
| Step 5 frame sampling and SQLite caption storage (`vision_demo.py`) | Verified with a **placeholder captioner** and a test clip |
| BLIP image-captioning inference and real captions | **Pending** |

The verified checks ran in a sandbox without network access (Python 3.12.3, SQLite 3.45.1). Anything
marked pending must be run on a machine with internet access before it is claimed in a demo or report.

## Quick start (standard library only)

```bash
python main.py demo.db      # build the database, run the searches, rules and alert
python main.py demo.db      # run again: 0 new frames, 0 new alerts
```

Tested on Python 3.12.3. No packages are needed for `main.py`, the tests or the benchmark.

Expected output of the first run (this was the actual output when verified):

```
Inserted 12 frames, skipped 0 duplicates
Matches for 'truck': 3
  Frame 1 | 09:00:00 IST | Main gate | Altitude: 25 m | Blue truck near the main gate
  Frame 2 | 09:00:10 IST | Main gate | Altitude: 25 m | Blue truck still near the main gate
  Frame 7 | 09:01:00 IST | Main gate | Altitude: 25 m | Blue truck returns to the main gate
Frames from 09:00:20 to 09:00:30 IST: 2
  Frame 3 | 09:00:20 IST | Main gate | Altitude: 25 m | Main gate is empty
  Frame 4 | 09:00:30 IST | Main gate | Altitude: 25 m | Person near the main gate
Truck visits: 2 (3 sightings)
  Visit 1: frames 1, 2 | 09:00:00-09:00:10 IST
  Visit 2: frames 7 | 09:01:00-09:01:00 IST
ALERT [loitering] Person loitering at Main gate, 09:01:40 IST | 30 s | frames 8,9,10
Loitering alerts: 1 new, 0 already stored
Alerts in database: 1
```

On the second run the first line becomes `Inserted 0 frames, skipped 12 duplicates` and the last two lines
become `Loitering alerts: 0 new, 1 already stored` and `Alerts in database: 1`.

## Agent demo (LangChain tool, read-only)

```bash
pip install langchain-core
python main.py demo.db
python agent_demo.py demo.db
```

`agent_demo.py` opens the database read-only, defines a LangChain tool `security_lookup`, and answers four
questions in one session: truck visits, loitering, the frames supporting that alert, and what the operator
should check next. The default mode is labelled **Python-selected tool calls** (no API key needed): Python
chooses the tool inputs and invokes the tool. It prints SHA-256 hashes of the database before and after to
show the Q&A did not change it.

Optional model-driven mode (**pending, never run**):

```bash
pip install langchain-anthropic
export ANTHROPIC_API_KEY=...        # your own key
python agent_demo.py demo.db        # the script runs model mode automatically when the key is set
```

The script prints which mode actually ran. If no key is set it prints `Model-driven mode: NOT RUN`.

## Vision demo (real video, BLIP base on CPU)

```bash
pip install opencv-python-headless transformers pillow
pip install torch --index-url https://download.pytorch.org/whl/cpu

python vision_demo.py caption your_clip.mp4 --db vision_captions.db     # 4 frames by default
python vision_demo.py list --db vision_captions.db                       # captions in timestamp order
python vision_demo.py caption your_clip.mp4 --db vision_captions.db     # rerun: no new rows
```

Options: `--frames 3|4|5`, `--clip-id NAME`, `--device cpu|cuda`. The first run downloads
`Salesforce/blip-image-captioning-base` (roughly 1 GB). No video is bundled with this project: use a
short clip you have the right to use, and record its source and licence in your report.
Captions go into a separate database (`vision_captions.db`); they do not yet feed the main-gate rules.

## Tests and benchmark

```bash
python -m unittest test_replay -v
python benchmark_replay.py
```

All 6 tests pass (about 0.04 s): replay twice leaves 12 frames and 1 alert; "truck" returns frames 1, 2, 7;
the inclusive range 09:00:20-09:00:30 returns frames 3 and 4; three sightings count as two visits;
frames 4-5 (pass-through) give no alert; the longer stay gives exactly one alert at 09:01:40 IST,
Main gate, 30 s, evidence frames 8, 9, 10.
### Actual unit test execution on macOS
'''
test_inclusive_time_range_returns_frames_3_and_4 (test_replay.ReplayTests.test_inclusive_time_range_returns_frames_3_and_4) ... ok
test_longer_stay_produces_exactly_one_alert_with_expected_details (test_replay.ReplayTests.test_longer_stay_produces_exactly_one_alert_with_expected_details) ... ok
test_replay_twice_leaves_12_frames_and_one_alert (test_replay.ReplayTests.test_replay_twice_leaves_12_frames_and_one_alert) ... ok
test_short_pass_through_frames_4_and_5_produces_no_alert (test_replay.ReplayTests.test_short_pass_through_frames_4_and_5_produces_no_alert) ... ok
test_three_truck_sightings_count_as_two_visits (test_replay.ReplayTests.test_three_truck_sightings_count_as_two_visits) ... ok
test_truck_search_returns_frames_1_2_7 (test_replay.ReplayTests.test_truck_search_returns_frames_1_2_7) ... ok

----------------------------------------------------------------------
Ran 6 tests in 0.011s

OK
'''

Python version : 3.13.9
Test Execution output : 
Benchmark (10,000 simulated frames, 5 runs, fresh temporary database each run, from the verified run):

| Measure | Result |
|---|---|
| Replay times (s) | 0.0259, 0.0343, 0.0224, 0.0228, 0.0219 |
| Median replay time | 0.0228 s |
| Throughput at median | 437,726 frames/s |
| One indexed range query (10:00:00-10:00:59) | 60 rows in 0.129 ms (single run) |

The replay timer covers sorting, 10,000 `INSERT OR IGNORE` statements and the final commit. It excludes
frame generation, database creation, connection open/close and printing. These are single-machine numbers
from one sandbox, with one commit at the end of the batch, so they show batch replay speed only, not live
per-frame ingestion or model speed.

## Project layout

```
main.py               12-frame replay, SQLite storage, searches, truck visits, loitering alert
agent_demo.py         read-only LangChain tool + four-question Q&A session
vision_demo.py        OpenCV frame sampling + BLIP captions saved to SQLite
test_replay.py        6 unittest tests on temporary databases
benchmark_replay.py   replay and range-query benchmark
docs/architecture.png system architecture diagram (SVG copy alongside)
docs/FlytBase_Report.pdf  written report
VOICEOVER.md          script and demo questions for the screen recordings
requirements.txt      optional dependencies for the agent and vision demos
```

## Architecture

![Architecture](docs/architecture.png)

1. **Input.** Simulated frames carry a frame ID, a text description, an IST timestamp, a location and the
   drone altitude (25 m). In the vision demo, real frames come from a video file via OpenCV instead.
2. **Storage.** SQLite table `frames` (primary key `frame_id`, index on `timestamp`) and table `alerts`.
   `video_captions` lives in a separate database.
3. **Rules.** Pure functions over the time-ordered frames: `count_truck_visits` and `detect_loitering`.
4. **Agent.** `security_lookup` is a read-only tool (SQLite opened with `mode=ro`) that returns structured
   results; a small session remembers which alert is under discussion.

## Design decisions

- **Standard library and SQLite for the core.** No installs are needed to reproduce the main results, and
  SQLite gives indexing, uniqueness and queries without running a server.
- **Frame ID as the primary key.** `INSERT OR IGNORE` makes replays safe: the same frame is never stored twice.
- **Sortable text timestamps.** Times are stored as zero-padded 24-hour `HH:MM:SS` (IST), so a plain
  `BETWEEN` query is inclusive, ordered and uses the timestamp index. ` IST` is added only for display.
  Limitation: there is no date, so this works within one day. Older Step 1 rows are migrated automatically.
- **Visit rule.** Consecutive truck sightings at the main gate form one visit; any frame without the truck
  ends it. Result: 3 sightings, 2 visits.
- **Loitering rule.** A person at the main gate for at least 30 seconds raises one alert per continuous stay.
  A frame mentioning departure ("walking away"), an empty gate or another location ends the stay.
  Alerts are stored with time, location, duration and evidence frame IDs; a uniqueness rule on
  `(alert_type, stay_start_frame_id)` prevents duplicates on rerun.
- **Read-only agent tool.** The Q&A cannot modify evidence, and a hash comparison demonstrates that.
- **BLIP base for captions.** BLIP generates sentence captions directly and the base model is small enough
  for CPU. CLIP was not chosen because it scores image-text similarity rather than writing captions.
  This is a design choice, not a measured comparison: no models were benchmarked against each other.
- **Keyword matching.** The rules and search match words in descriptions. This suits the simulated
  descriptions; free-form VLM captions would need more robust matching.

## AI tools and their impact

Claude (Anthropic) was used throughout, step by step: it wrote the SQLite schema, replay and query code, the
visit and loitering rules, the LangChain tool and demo, the vision demo, the tests and benchmark, and this
documentation. It also ran the scripts in a sandbox and reported the actual outputs, which caught issues
early (for example, a draft query-plan check that did not match the SQL being timed, and an invalid-timestamp
test that was rerun with valid data). The author reviewed the requirements and results. Claude could not run
LangChain or BLIP in its sandbox (no network), which is why those items remain pending.

## Limitations and next steps

- Real LangChain, model-driven tool calling and BLIP inference are still to be run and recorded.
- BLIP captions are not yet connected to the main-gate frames table or the alert rules.
- No dates in timestamps; one location (the main gate) drives the rules.
- Possible improvements: caption-to-rules bridge, video summarisation, time-range questions for the agent,
  multi-day timestamps, and per-frame ingestion benchmarks.

  macOS Execution Verification

The prototype was executed on macOS using Python 3.13.9.

* All 6 unit tests passed.
* Successfully inserted 12 simulated drone frames.
* Replay skipped all 12 duplicate frames.
* Detected 2 truck visits across 3 sightings.
* Generated one loitering alert lasting 30 seconds.
* Successfully executed the four-question LangChain tool demo using Python-selected tool inputs.
* Database integrity verified: Database unchanged: True.

Benchmark Results

* Simulated frames: 10,000
* Benchmark runs: 5
* Median replay time: 0.0096 seconds
* Throughput: 1,036,686 frames/second
* Indexed range query: 60 rows in 0.037 ms

These measurements represent simulated batch replay performance, not live video processing speed.

Vision AI Verification

* Model: Salesforce/blip-image-captioning-base
* Frames sampled: 4
* Captions generated and stored: 4
* Captions retrieved: 4
* Duplicate captions skipped on replay: 4
* Final database records: 4

* ## Demo Video

The demonstration includes drone frame replay,
SQLite storage, security alerts, agent Q&A,
unit testing, performance benchmarking and
BLIP vision caption generation.

[Watch the complete demo with voiceover](https://drive.google.com/file/d/1yeyc0N0kDT9sKqUKHTsrVvF__y5Moys9/view?usp=sharing)

Limitations

Model-driven agent execution was not performed because an Anthropic API key was unavailable. Vision caption accuracy requires comparison with the original video. The vision pipeline remains separate from the simulated security rules.
