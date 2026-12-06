---
name: replay-analysis
description: Analyze and verify Goal 4 Tracker telemetry replays, phase maps, match reports, and spatial events. Use when changing replay, export, timeline, event analysis, or match comparison.
---

Identify the input artifact and its sampling rate before analysis: raw telemetry JSONL, positions, match log, phase map, or generated report. Preserve the original recording and write derived output to the project export area.

Keep time bases explicit. Distinguish wall-clock seconds, emulator frames, sample indices, match time, and replay speed. Check ordering, gaps, duplicate timestamps, phase boundaries, score events, and whether a derived event is supported by enough samples.

For spatial analysis, validate field coordinates, player identity, ball position, team ownership, and missing points before calculating territory, movement, passes, or heatmaps. State when interpolation or smoothing is used and avoid presenting it as observed data.

Use the smallest relevant replay or fixture first, then broaden. Run the affected replay and export tests, inspect the generated HTML/JSON, and summarize input, transformations, output path, and limitations.
