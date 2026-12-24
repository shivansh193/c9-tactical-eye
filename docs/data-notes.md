# Database notes

Built by `tacticaleye_pipeline.ingest` from the VALORANT feeds.

## Checked against GRID's own totals

Per-player, per-map kills, deaths, assists and damage were compared on a sample of
150 series. Real differences were on two maps, each missing a round that the feed
did not close properly. Bench players with all-zero stats are left out on purpose.

## Know before using

- 43 rounds across 37 maps are missing (about 0.1%), where the feed lacks an end-of-round record.
- Filter on `games.valid`; GRID marks some maps invalid.
- `events.headshot` is inferred from the lethal damage event and is NULL for a few
  percent of kills. For headshot %, use `player_rounds.hits_head / (head+body+leg)`.
- `buy_type` applies the PRD's thresholds to average loadout per player. Pistol
  rounds come out as `eco`. "bonus" means a non-full, non-eco buy after a win.
- No combat score (ACS) in the feed, so there is no such column filled.
- VCT Americas 2025 positions are sampled once a second, others about five times.
- VCT Americas and Masters are 2025 only; 2026 matches are Game Changers.
- A small share of kill positions (under 1%) fall outside the map's stated bounds.
- Not loaded yet: damage events, weapon pickups, casts outside GRID's feed.

## Utility spots

- DBSCAN per agent, ability and side, with a 3 m radius (the PRD says 5 m, which
  chained casts into spots 30 m wide) and at least 3 casts and 4% of that ability's casts.
- Share = rounds with a cast from the spot / rounds the team had that agent on that side.
- Ranked by the lower end of the 95% Wilson range. Under 12 rounds is marked limited.

## Operator profiler

- "Holding the Operator" means it is the player's best weapon when buy time ends.
  Operators picked up later in a round are not counted as Operator rounds.
- The feed has no shot events: timing, spots and movement come from Operator kills.
- Sub-scores are percentiles among players with 12+ Operator rounds on the map,
  under the same side and date filters.
- Movement needs 5 rounds with two or more Operator kills; otherwise it is left out
  and the other weights are rescaled.
- Threat level is the average of first-kill rank, aggression and kill-round rank.
  These definitions and thresholds are our choices and are not validated.

## Anti-strat

- Gate: at least 12 rounds and a 45% share. Below 12 (but at least 5) is greyed out.
- Site preference uses plants and needs a share 10 points above an even split.
  Rounds where they never planted are not counted, so it says nothing about fakes.
- Confidence is "high" at 30+ rounds with a range no wider than 30 points.
- Ranked by the low end of the Wilson range, reduced if the habit faded in the
  last 5 maps.
- Area names are the nearest map callout to the spot, so they can be approximate.
- Counters are general text written per ability type, not tested advice.
  Edit `api/tacticaleye_api/counters.py` with a coach's input.

## Execute patterns

- A round is the attacking team's casts, kills and deaths after buy time and up to
  the plant (last 20 events, at least 3).
- DTW compares position, time and event type, with a window of 3. The PRD used
  named zones; this uses distance between positions.
- HDBSCAN: minimum cluster 4, minimum samples 2.
- On 40 team-map samples (median 64 attack rounds): 71% of rounds were grouped
  (80% of samples reached the 60% target), and 89% of plants in a group were on
  the same site against 51% by chance (82% of samples reached 80%). Plants are not
  compared, but positions near the plant are, so this is a sanity check, not proof.
- Names are heuristic. "Fast" is under 30 s, "Late" over 60 s; "execute" means two
  casts within 3 s in most rounds.
- Not built: renaming patterns, animation, PDF playbook export.

## Round predictor

- XGBoost on what is known when buy time ends, from the attacking side. It does
  not know the teams.
- Split by date: fit on 25,950 rounds, early stopping on 6,456, tested on 8,189
  from 30 April 2026. The test period has no VCT Americas matches, only Game Changers.
- Test AUC 0.702, Brier 0.217. Loadout difference alone: AUC 0.695, Brier 0.219.
  A constant guess: Brier 0.250. Most of the signal is money.
- Probabilities were already close to observed rates, and isotonic calibration (in
  the PRD) made the test loss very slightly worse, so it is not applied.
- Money, Operators and ultimate points are constrained to move the estimate only
  in the sensible direction.
- Tried and left out: a team-strength term raised AUC to 0.707. Not used, so the
  what-if sliders stay team-independent. Agent synergy was not tried.
- "Next buy" and pattern counts are plain history, not predictions from the model.

## Self-scouting

- A habit is a repeated choice: plant site, who is in the opening duel, Operator
  on full buys, buy after a lost pistol, and where each ability is cast from.
- Concentration is the chance that two different rounds made the same choice. It
  does not inflate with small samples the way a top share does.
- A habit's number is its rank against teams with at least 12 rounds on that map
  (at least 8 teams). The score is the mean of those numbers, given at least 3.
- Utility spots are listed when one area covers 45% of the rounds with a cast and
  is 15 points above other teams. Without the second rule the list filled with
  abilities everyone casts from the same place.
- Changes compare the last 5 maps with earlier ones: KL divergence of at least
  0.10 nats and a z-test corrected for the number of options tested.
- Calibration on 40 team-maps with 10 or more maps: 1.9 changes flagged each,
  against 0.23 when the match order was shuffled. Roughly 1 flag in 8 may be chance.
  With the PRD-style threshold alone and no correction, shuffled order flagged as
  many as the real order.
- Win counts are what happened, not evidence that another option would win more.
- Cloud9's matches in this data are from 2025 only. Cloud9 GC has 2026 matches.
- Not built: the PRD's isolation forest (too few matches per map to fit one) and
  alerts "since last analysis" (nothing stores earlier results). Default defence
  positions are only covered through where defenders cast utility.

## Style drift

- One value per match for each habit: Operator on full buys, buying up after a
  lost pistol, force buys, first kill and plant timing, and each agent's pick rate.
- At each match, the next 5 are compared with up to 15 before (at least 8) with a
  two-sample KS test. A habit counts if it moved 15 points (8 s for timing) and
  p < 0.01. Three habits together mark a shift; shifts are at least 5 matches apart.
- Agent picks are tested after subtracting what all teams pick on those maps, so
  a change of map pool alone does not count.
- Calibration on 49 teams with 13 or more matches: 0.94 shifts per team, against
  0.03 with match order shuffled. The PRD's p < 0.05 gave 1.55 and 0.22.
- Of 46 shifts, 36 moved agent picks only. Game balance changes move these for
  many teams at once, and this view does not separate that from a team's own choice.
- New players and new major patches are shown beside a shift. That is timing, not cause.
- Roster changes come from who played, not from VLR.gg. A substitute looks like one.
- Not built: site preference (too map-specific to follow across matches).

## Public snapshot

- The local static export includes Cloud9, Cloud9 GC and teams with valid maps whose event name
  contains "VCT Americas". Team, map and side are the only interactive scouting filters.
- Utility spots seen in only one round are omitted.
- Heatmap cells with fewer than 2 events are omitted. This is the public-demo suppression rule,
  not a guarantee of anonymity; organisers must approve publication before deployment.
- Operator profiles list players with 12 or more Operator rounds, by in-game name. Timing bins
  with one kill, spots with fewer than 2 kills and a median from one kill are hidden.
- Match-by-match style drift is unavailable. Execute examples, individual
  event paths and opening-duel player choices are also omitted from snapshot responses.
- Prediction snapshots use three fixed, team-independent inputs: standard full buy
  (4200/4200 loadout, 3-3 score, +1 streak, 0/0 Operators, 20/20 ult points); attack economy
  disadvantage (1800/4200, 2-5, -2, 0/1, 10/20); and attack economy advantage
  (5000/3500, 6-2, +3, 1/0, 30/15). These are illustrative presets, not validated recommendations.
