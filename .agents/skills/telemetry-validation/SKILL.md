---
name: telemetry-validation
description: Validate Goal 4 Tracker live telemetry from the emulator, RAM/WRAM decoding, and frame streams. Use when changing capture, address maps, field detection, player state, score, possession, or live JSON output.
---

Read the current RAM map, decoder, and live output schema before changing telemetry code. Treat `export/address_map.json`, `telemetry.py`, `field_detector.py`, and the relevant audit documents as evidence, not as interchangeable guesses.

Check both structural validity and game plausibility: expected player and ball counts, coordinate bounds, phase transitions, score monotonicity, possession changes, speed limits, timestamps, frame gaps, and stale-state behavior. Distinguish an absent signal from a zero value.

Use recorded fixtures or a bounded live capture when possible. Compare decoded values with screen observations or an established audit; do not mark an address confirmed from a single frame. Preserve raw captures and report confidence, unknown fields, and sampling limitations.

Run focused tests such as `pytest test_wram.py test_positions_exact.py test_live_map.py` plus the affected tests. Report observed anomalies separately from suspected decoder bugs, and never silently clamp or invent telemetry to make the dashboard look stable.
