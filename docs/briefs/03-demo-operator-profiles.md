# Brief 03: Operator profiles in the public demo

## Goal
The demo from brief 01 shows the Operator view, with pro players' in-game names. The owner
approved including the names.

## Task
1. In `export_demo.py`, export `/operators` for each team, map and side, and
   `/operator-profile` for each listed player.
2. List only players with enough data (the API's `enough_data`, 12 rounds). No profile file
   for anyone else.
3. Publish no single event: null `median_kill_seconds` when a player has fewer than 2 kills,
   zero any timing bin with a count of 1, and drop spots with fewer than 2 kills. Say on screen
   that bins with one kill are hidden.
4. Enable the Operators tab in snapshot mode. Keep player, agent, buy and date filters hidden.
   Update the on-screen note and `docs/public-demo.md`.
5. Add tests on synthetic data for the rules in steps 2 and 3.

## Done when
Tests, lint and the snapshot build pass. Do not commit, push or deploy. Do not open or print
files in `data/` or the exported snapshot.
