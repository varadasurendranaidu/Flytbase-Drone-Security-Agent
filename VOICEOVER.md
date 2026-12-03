# Voiceover guide for the demo videos

The assignment requires screen recordings **with your own voiceover**. Record each part below as a separate
short video (or one video with chapters). Speak in your own words; the lines here are suggestions.
Put the view-access links in the PDF report where it says `[VIDEO LINK PLACEHOLDER]`.

**Be upfront about what is simulated and what is pending.** Say that the main-gate frames are text
descriptions with telemetry, and only claim what you have actually run on your machine. Three items
were never run when this guide was written: real LangChain, model-driven tool calling and BLIP captioning.
If you run them before recording, show them; if not, say they are pending.

Before recording: open a terminal in the project folder and delete any old `demo.db`.

---

## Video 1 - Replay, indexing, searches and the alert (about 2 minutes)

**Show:** `python main.py demo.db`, then run it again.

**Say:**
1. "This is a prototype for a docked drone watching a main gate. I simulate 12 video frames as text descriptions with telemetry: IST time, location and a 25 metre altitude."
2. "Each frame goes into SQLite. The frame ID is the primary key, so replaying the same data cannot create duplicates, and there is an index on the timestamp."
3. (Point at the output.) "A search for 'truck' returns frames 1, 2 and 7. The inclusive time range 09:00:20 to 09:00:30 returns frames 3 and 4."
4. "Truck visits: three sightings, but frames 1 and 2 are one visit and frame 7 is a second one, so two visits."
5. "The loitering rule needs a person at the gate for 30 seconds. Frames 4 and 5 are a short pass-through, because 'walking away' ends the stay, so no alert. Frames 8, 9 and 10 span 30 seconds, so one alert fires at 09:01:40 IST with those three frames as evidence."
6. (Run it again.) "Second run: zero frames inserted, twelve skipped, no new alert."

**Expected on screen:** `Inserted 12 frames, skipped 0 duplicates`, `Matches for 'truck': 3`,
`Truck visits: 2 (3 sightings)`, `ALERT [loitering] Person loitering at Main gate, 09:01:40 IST | 30 s | frames 8,9,10`.
On the second run: `Inserted 0 frames, skipped 12 duplicates` and `Loitering alerts: 0 new, 1 already stored`.

---

## Video 2 - Agent questions and answers (about 2 minutes)

**Show:** `pip install langchain-core` (if needed), then `python agent_demo.py demo.db`.

**Say:** "The agent uses a LangChain tool that opens the database read-only. In this mode Python chooses the tool inputs, so no API key is needed; the output labels it 'Python-selected tool calls'. The hash of the database file is the same before and after, which shows the questions did not change the evidence."

Ask these four questions, in this order, in the same session:

| # | Question | Answer you should see |
|---|---|---|
| 1 | How many times did the blue truck visit the main gate? | The truck visited the main gate 2 times across 3 sightings (supporting frames 1, 2, 7). |
| 2 | Did anyone loiter near the main gate? | Yes. Alert #1: person loitering at Main gate at 09:01:40 IST for 30 seconds. |
| 3 | Which frames support that alert? | Alert #1 is supported by frames 8, 9, 10 (09:01:10, 09:01:25 and 09:01:40 IST). |
| 4 | What should the operator check next? | Recommendation: review frames 8, 9, 10 (09:01:10-09:01:40 IST, Main gate) to confirm who the person is and whether their presence was expected. |

**Say for question 3:** "This question says 'that alert'. The session remembers that alert #1 was selected in the previous answer."
**Say for question 4:** "This is a recommendation, and it is based on the stored evidence."

**Status note (do not skip):** These answers were checked while this project was being built using a stand-in
for the LangChain tool. The first thing to check when you record is that the tool line printed at the top
shows a real LangChain class (it starts with `langchain_core.tools`), and that the four answers match the table.
If they differ, describe what you see. If you also set `ANTHROPIC_API_KEY` and install `langchain-anthropic`,
the script runs a model-driven mode, which was **never run**; only show or mention it if it runs for you.

---

## Video 3 - Real video captioning (about 2 minutes) - record only after BLIP has run

**Show:**
```bash
pip install opencv-python-headless transformers pillow
pip install torch --index-url https://download.pytorch.org/whl/cpu
python vision_demo.py caption your_clip.mp4 --db vision_captions.db
python vision_demo.py list --db vision_captions.db
python vision_demo.py caption your_clip.mp4 --db vision_captions.db
```

**Say:** "OpenCV picks frames spread across the clip, and a pretrained BLIP model describes each one on CPU. Each caption is saved with the clip name, the time in seconds and the model name. Listing shows them in time order, and running it again adds no new rows."
Then compare one or two captions with the frame: say one detail the caption got right and one it missed.

**If BLIP has not been run:** do not record this video with made-up captions. Say in the report that BLIP inference is pending.
Frame sampling and storage were checked only with a placeholder captioner. Use a clip you have the right to use
and note its source and licence.

---

## Video 4 - Tests and benchmark (about 1 minute)

**Show:** `python -m unittest test_replay -v`, then `python benchmark_replay.py`.

**Say:** "Six tests run on temporary databases: duplicate-safe replay, the truck search, the inclusive time range, visit counting, the pass-through that gives no alert, and the single loitering alert. All six pass."
"The benchmark replays 10,000 simulated frames five times and reports the median time and frames per second. It also times one indexed range query separately. It measures the storage layer only, with no model and no printing inside the timer, and the numbers depend on my machine."

**Reference numbers from the build sandbox (yours will differ):** median replay 0.0228 s, about 437,726 frames/s,
range query 60 rows in 0.129 ms.

---

## Closing line (any video)

"What is still to do: run real LangChain and the model-driven mode, run BLIP on a real clip, and connect the captions to the alert rules."
