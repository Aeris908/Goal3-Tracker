---
name: live-dashboard-testing
description: Test the Goal 4 Tracker browser dashboard and local live server across disconnected, reconnecting, replay, and active-match states. Use when changing frontend, tracker_web.py, live exports, or packaging.
---

Cover the state transitions that matter during a match: page loads before the emulator, live connection succeeds, data becomes stale, the server reconnects, a match ends, and a saved replay opens offline. Verify visible status, score, phase, players, ball, map, timestamps, and error messages for each state.

Use the project’s existing browser tests and preview server. Prefer a deterministic fixture or recorded export before a live emulator. Check that `live.html`, `positions_live.html`, replay pages, and static assets work from the packaged layout as well as the source tree.

Validate behavior at desktop and narrow viewport sizes, including readable critical values, keyboard or touch controls, and no unbounded polling or duplicate timers after reconnect. Keep browser failures separate from telemetry failures.

Run focused checks such as `pytest test_tracker_web.py test_live_map.py test_live_map_browser.py test_frontend_integration.py`, then the smallest relevant additional suite. Report browser, server, fixture, and packaging limitations explicitly.
