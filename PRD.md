# C9 TacticalEye — Product Requirements Document
## VALORANT Visual Scouting Intelligence Platform
### Cloud9 x JetBrains "Sky's The Limit" 2026 — Category 1 (VAL/GC)

---

## 1. Why This Wins

### 1.1 Competitive Landscape
7+ teams are building Category 1 scouting tools. The common approach:
- GRID telemetry → 2D heatmap overlay
- Basic operator profiler (buy frequency + hold angles)
- Anti-strat from naive frequency thresholds (no confidence modeling)
- FastAPI/Flask + React/Next.js + D3/Three.js
- Many use synthetic/sample data because they never got GRID access working

**What every competitor misses — and what we build:**

| Gap in the field | Our technique | Why it wins |
|---|---|---|
| Everyone does player-level stats only | **Team-level execute detection** via temporal sequence mining | Coaches scout *plays*, not just players — "they run A-split 40% of the time" is 10x more useful than "player X stands here" |
| All visualization, zero prediction | **Round outcome predictor** via gradient-boosted ensemble | Moves scouting from "what happened" to "what will happen next round given this economy state" |
| No one questions their own team | **Self-scouting anomaly detection** via isolation forest | "Your B-hold on Haven is predictable" is the insight no other tool surfaces |
| Anti-strat is frequency counting | **Evidence-gated prescriptions** with Wilson confidence intervals | Coaches see uncertainty, not false confidence from 3-round samples |
| Heatmaps are CSS circles on images | **WebGL kernel density estimation** via deck.gl HeatmapLayer | Actual density fields with bandwidth selection, not scatter plots pretending to be heatmaps |
| Static analysis only | **Temporal drift detection** via rolling-window divergence testing | "This team changed their B-hold style 3 matches ago" — meta shifts become visible |

### 1.2 Core Philosophy
> Scouting moves through four levels: **descriptive** (what happened) → **diagnostic** (why) → **predictive** (what next) → **prescriptive** (what to do about it). Every competitor stops at level 1. We build to level 4.

---

## 2. Data Architecture

### 2.1 Source: GRID Riot Open Access
GRID's Series Events API delivers match telemetry over WebSocket as JSON transactions. Each update contains both events and resulting state. Available via Riot Open Access (delayed, free, same granularity as live).

**Raw event schema we ingest:**
| Table | Fields | Grain |
|---|---|---|
| `series` | id, tournament_id, teams[], maps[], date, patch | Per-series |
| `rounds` | id, series_id, map, round_num, side, winner, win_condition, score_atk, score_def, buy_type | Per-round |
| `player_rounds` | round_id, player_id, team_id, agent, loadout_value, weapon, armor, credits_remaining, alive_at_end | Per-player-round |
| `events` | id, round_id, type (kill/death/plant/defuse/ability_cast), player_id, victim_id, x, y, timestamp_ms, weapon, headshot | Per-event |
| `abilities` | event_id, agent, ability_slot (C/Q/E/X), cast_x, cast_y, cast_timestamp_ms | Per-ability-cast |

**Key constraint:** GRID gives `(cast_x, cast_y)` — where the player stands when casting — not where the ability lands. We handle this two ways:
1. **Cast-position clustering is itself a tactical signal.** "Player X always smokes from this corner" tells a coach where to find them during setup, which is actionable for anti-stratting.
2. **Agent-geometry inference.** For fixed-trajectory abilities (Omen paranoia, Sova recon), cast position + agent + map geometry constrains landing zone to a cone. We model this as a probabilistic fan, not a point.

### 2.2 Storage: DuckDB (Embedded Columnar)
No PostgreSQL, no Docker, no server process. DuckDB is embedded, columnar, SQL-compatible, and ships as a single `.duckdb` file.

**Why this matters for the hackathon:**
- Demo runs with zero infra setup (judge clones repo → `npm run dev` → working)
- Columnar layout is perfect for our workload: aggregate thousands of rounds by map/agent/side
- Analytical SQL (window functions, CTEs) replaces boilerplate pandas
- Single file = portable, versionable, inspectable

**Schema design principle:** Normalize on write, denormalize on read. Raw tables above are normalized. Materialized views pre-compute the aggregates every dashboard panel needs:

```sql
-- Example: Pre-computed player-map-agent stats
CREATE TABLE mv_player_stats AS
SELECT
  player_id, map, agent, side,
  COUNT(*) as rounds,
  AVG(acs) as avg_acs,
  AVG(adr) as avg_adr,
  SUM(CASE WHEN kast THEN 1 ELSE 0 END)::FLOAT / COUNT(*) as kast_pct,
  SUM(first_kill)::FLOAT / NULLIF(SUM(first_kill + first_death), 0) as fk_fd_ratio,
  AVG(headshot_pct) as avg_hs_pct,
  SUM(CASE WHEN clutch_won THEN 1 ELSE 0 END)::FLOAT
    / NULLIF(SUM(CASE WHEN clutch_situation THEN 1 ELSE 0 END), 0) as clutch_rate
FROM player_round_stats
GROUP BY player_id, map, agent, side;
```

### 2.3 Feature Engineering Pipeline
Raw events → derived features, computed once per data pull and cached.

**Layer 1 — Per-player aggregates:**
- Standard stats: ACS, ADR, KAST%, HS%, FK/FD ratio, clutch rate (1vX)
- Splits: by map × side × agent × buy_type × patch
- Trend: exponentially weighted moving average (α=0.3) over last N series for form detection

**Layer 2 — Spatial features:**
- Kill/death/ability coordinates → Gaussian KDE (bandwidth selected via Silverman's rule, adjusted per map scale)
- Utility cast positions → DBSCAN clustering (ε=5m map units, min_samples=3) → named zones
- Operator hold positions → angular binning relative to map geometry (8 sectors per site)

**Layer 3 — Economy features:**
- Buy classification: full buy (>3900), force buy (1000-3900), eco (<1000), bonus (won previous)
- Team credit state at round start → decision label (buy/save/force)
- Economy efficiency: actual win rate on each buy type vs. expected (league average baseline)

**Layer 4 — Temporal features:**
- Rolling window (last 5 matches vs. last 20): KL divergence between position distributions
- Trend slopes: linear regression on stat time series → "improving/declining/stable" per metric
- Consistency score: coefficient of variation on round-to-round performance

**Layer 5 — Team-level features (this is what no one else builds):**
- Round event sequences: ordered list of (event_type, player_role, map_zone, relative_timestamp) per round
- Site preference: fraction of attack rounds executed toward each site, by map
- Rotation speed: average time from first contact to spike plant when switching sites
- Default vs. execute classification: rounds with ≥3 synchronized events within 5s = "execute"; others = "default"

---

## 3. ML Models — Technical Specification

### 3.1 Execute Pattern Recognition
**Problem:** Given a team's attack rounds on a map, identify repeating tactical patterns (executes, fakes, splits) that a coach can name and counter.

**Technique:** Temporal sequence mining with DTW-based similarity clustering.

**Pipeline:**
1. **Encode each round** as a fixed-length event sequence: for each team event in the round, record `(event_type, map_zone, relative_time_seconds)`. Pad/truncate to 20 events per round. Map zones are pre-defined (e.g., A-Main, A-Short, B-Main, Mid, Spawn — ~12 zones per map).
2. **Compute pairwise similarity** using Dynamic Time Warping (DTW) with Sakoe-Chiba band (window=3). DTW handles the fact that the same execute can unfold at slightly different speeds across rounds.
3. **Cluster with HDBSCAN** (min_cluster_size=4, min_samples=2). HDBSCAN over k-means because we don't know how many distinct executes a team runs, and we want noise points (one-off rounds) to stay unclustered.
4. **Label clusters** by dominant site and event composition: "A-Split" = {majority A-site events, entry from ≥2 zones}; "B-Execute" = {majority B-site events, ≥2 ability casts within 3s}. Labels are heuristic, not learned — coaches can rename them.
5. **Compute per-execute metrics:** frequency (% of attack rounds), success rate (% won), economy correlation (which buy types trigger which execute), recency (last time run).

**Output for dashboard:** Execute library per team per map. Each entry: name, frequency, success rate, map visualization (arrows showing player movement zones + ability cast zones + timing), example rounds (links to VOD timestamps if available).

**Validation:** Cross-validate on held-out rounds. A good model assigns ≥60% of attack rounds to a cluster (teams are structured, not random) with cluster purity (same-site rounds) ≥80%.

### 3.2 Round Outcome Predictor
**Problem:** Given the game state at round start, predict P(team wins this round) and likely play style.

**Technique:** Gradient-boosted ensemble (XGBoost) with isotonic calibration.

**Features (per round start):**
| Feature | Type | Description |
|---|---|---|
| `team_loadout_value` | float | Sum of all 5 players' loadout values |
| `opp_loadout_value` | float | Opponent total loadout |
| `loadout_diff` | float | team - opponent |
| `buy_type` | categorical | full/force/eco/bonus |
| `opp_buy_type` | categorical | |
| `score_diff` | int | team score - opponent score |
| `side` | binary | ATK/DEF |
| `map` | categorical | one-hot encoded |
| `streak` | int | consecutive wins (positive) or losses (negative) |
| `team_has_operator` | int | count of Operators on team |
| `opp_has_operator` | int | |
| `ult_advantage` | float | (team ult points ready) - (opp ult points ready), normalized |
| `agent_comp_synergy` | float | pre-computed synergy score for the agent combination |
| `first_half_score` | int | if second half, what was the first-half result |

**Training:** On historical VCT/Masters/Challengers data (target: 2000+ series, 50K+ rounds). 80/20 temporal split (train on older matches, test on recent).

**Calibration:** Raw XGBoost probabilities → isotonic regression calibration. This ensures that when the model says "67% win chance," teams actually win ~67% of the time. Calibration curves are shown in the methodology writeup.

**Output:** Per-round probability bar + predicted play style (most-likely execute pattern given economy + history). "They're on a force buy after losing pistol — 73% chance of Spectre aggression, expect B-push (their most common force play at 41%)."

### 3.3 Operator Aggression Scorer
**Problem:** Classify an Operator player's style as aggressive, passive, or hybrid — and quantify it.

**Technique:** Composite score from 4 sub-metrics, clustered into style labels.

**Sub-metrics:**
1. **Timing percentile:** How early in the round they take their first shot (0th = instant peek, 100th = last alive). Computed as percentile rank within all Operator rounds on the same map.
2. **Angle diversity:** Shannon entropy over their binned hold positions. High entropy = unpredictable angles. Low = one-trick.
3. **Repositioning rate:** Fraction of rounds where they take shots from ≥2 distinct zones. High = mobile aggressor.
4. **FK dominance:** First-kill rate when holding Operator, relative to team average.

**Composite:** Weighted sum (timing: 0.3, diversity: 0.2, repos: 0.3, FK: 0.2) → 0–100 "aggression score." 0–33 = Passive Anchor, 34–66 = Hybrid, 67–100 = Aggressive Peeker.

**Dashboard output:** Player card with aggression score, radar chart of sub-metrics, top 3 hold angles on map with frequency badges, timing histogram.

### 3.4 Anti-Strat Engine
**Problem:** Generate actionable counter-strategies backed by statistical evidence, not hunches.

**Technique:** Evidence-gated prescription generation with Wilson score confidence intervals.

**Pipeline:**
1. **Mine tendencies:** For each opponent player/team on each map/side, compute behavioral frequencies. Example: "Cypher places tripwire on B-Main 73% of defending rounds on Ascent (n=47)."
2. **Apply evidence gate:** Only surface tendencies that pass BOTH thresholds:
   - Minimum sample: n ≥ 12 rounds
   - Minimum share: frequency ≥ 45% (they do it more often than not)
3. **Compute confidence interval:** Wilson score interval at 95% confidence. This handles small samples correctly (unlike naive p ± 1.96√(p(1-p)/n) which breaks near 0 and 1).
4. **Generate counter-play:** Template-based mapping from tendency → counter. Example: "High-frequency B-Main tripwire → Check B-Main with dart/drone before pushing." Counter-play templates are hand-authored (domain knowledge), not generated.
5. **Rank by confidence × impact:** High-confidence, high-frequency tendencies surface first. Low-confidence tendencies are shown grayed with "⚠ limited data."

**Anti-strat card format:**
```
TENDENCY:  Cypher B-Main tripwire (73%, n=47, CI: [59%, 84%])
COUNTER:   Clear B-Main with Sova drone before entry
EVIDENCE:  Consistently placed rounds 1-12 and 15+. Drops to 40% on eco rounds.
CONFIDENCE: HIGH (n=47, narrow CI)
```

### 3.5 Self-Scouting Anomaly Detector
**Problem:** Detect when Cloud9's own play patterns have become predictable enough for opponents to exploit.

**Technique:** Isolation forest on team behavioral feature vectors, with KL-divergence alerting.

**Pipeline:**
1. **Compute Cloud9's behavioral fingerprint per map:** A vector of ~30 features (site preference %, execute frequencies, default hold positions, Operator timing, buy patterns).
2. **Fit isolation forest** on historical fingerprints (each match = one sample). Anomaly score measures how "normal" a recent match's play is relative to history.
3. **KL divergence alerting:** Compare rolling distribution (last 5 matches) vs. historical distribution (last 20) for each feature. Alert when KL divergence > threshold (calibrated empirically, start at 0.15 nats).
4. **Surface as warnings:** "Your A-execute frequency on Ascent has risen from 35% to 61% over the last 5 matches — opponents may be adapting." Include recommended variation.

**Dashboard output:** Predictability score (0–100, higher = more predictable), top 3 most predictable tendencies with specific numbers, suggested diversification.

### 3.6 Temporal Drift Tracker
**Problem:** Detect when an opponent's play style changes over time (roster swap, new coach, patch adaptation, meta shift).

**Technique:** Sequential change-point detection with sliding-window KS tests.

**Pipeline:**
1. For each behavioral feature (site preference, agent pick rate, Operator buy frequency, etc.), maintain a time-ordered series indexed by match date.
2. Sliding window: compare last 5 matches vs. previous 15 using two-sample Kolmogorov-Smirnov test. Flag features where p < 0.05.
3. Aggregate: if ≥3 features flag simultaneously → "significant style shift detected."
4. Correlate with known events: patch dates, roster changes (from VLR.gg data if available).

**Dashboard output:** Timeline view with change-point markers. Hover shows what changed and by how much. "Since Nov 15: Passive B-hold → Aggressive B-push (+28pp), Operator buy rate dropped 15pp."

---

## 4. Features — Complete Specification

### Tier 1: Must Ship (MVP — Week 1-2)

#### F1. Interactive Map Viewer
- 2D VALORANT maps (all competitive maps: Ascent, Bind, Haven, Split, Icebox, Breeze, Fracture, Pearl, Lotus, Sunset, Abyss, Summit, Corrode) with overlay system
- **Rendering:** HTML5 Canvas base layer (map image) + deck.gl overlay layers (WebGL). deck.gl handles heatmaps natively via `HeatmapLayer` with configurable radius, intensity, and color ramp.
- Pan/zoom via deck.gl's built-in `OrthographicView` controller
- Layer toggle: kills, deaths, ability casts, first kills, plants — each a separate deck.gl layer with independent opacity
- Filter bar: team selector, map selector, side (ATK/DEF/both), round range, buy type (full/eco/force/bonus), agent, player, date range
- **Coordinate mapping:** GRID coordinates → map image pixels via affine transform (3-point calibration per map, stored as config)

#### F2. Player Heatmaps — KDE-based
- **Method:** Gaussian kernel density estimation, not scatter plot. Uses `deck.gl HeatmapLayer` with Silverman bandwidth rule, per-map calibrated.
- **Layers:** Kill positions, death positions, ability cast positions, first-kill positions
- **Split views:** Overlay mode (all on one map) or side-by-side comparison (player A vs player B, or team A vs team B)
- **Normalization:** Density normalized per-player per-round-count to allow fair comparison across players with different sample sizes

#### F3. Utility Placement Clustering
- **Method:** DBSCAN (ε = 5 map-distance units, min_samples = 3) on ability cast coordinates
- **Visualization:** Cluster centroids shown as icons on map, sized by frequency, colored by agent. Click to expand: show individual cast positions, frequency badge ("84% of rounds"), round-type breakdown
- **Agent-specific views:** Sentinel setups (tripwires, alarm bots by zone), Controller smokes (cast-from positions), Initiator info-gathering (drone/dart launch positions)
- **Comparison overlay:** Toggle "league average" to show how this team's utility differs from the field

#### F4. Operator Profiler
- Aggression score (0–100) with radar chart breakdown (Section 3.3)
- Primary holder identification per map per side
- Hold angle map: top 5 positions with frequency + FK rate per position
- Timing histogram: shot timing distribution within round
- Buy-trigger analysis: which economy states cause Operator purchases
- "Threat level" badge: combines FK rate, aggression, and consistency into a single coaching-friendly label

#### F5. Stats Dashboard
- **Metrics:** ACS, ADR, KAST%, FK/FD ratio, HS%, clutch rate (1v1, 1v2, 1v3+), trades given/received
- **Splits:** By map, by agent, by side, by buy type
- **Trend sparklines:** Last 10 matches per metric, with EWMA trendline
- **Economy efficiency panel:** Win rate on eco/force/full vs. expected (league baseline), credit efficiency (damage per credit spent)
- **Comparative:** Selected player vs. role average across VCT

#### F6. Anti-Strat Engine
- Evidence-gated prescriptions (Section 3.4)
- Wilson confidence intervals on every tendency
- Minimum evidence thresholds (n ≥ 12, frequency ≥ 45%)
- Counter-play templates: hand-authored domain mappings
- Ranking: confidence × frequency × recency weighting
- Export: individual anti-strat cards or full pre-match brief

### Tier 2: Differentiators (Week 2-3)

#### F7. Execute Pattern Library
- Detected executes per team per map (Section 3.1)
- **Map visualization:** Arrows showing zone-to-zone movement, ability cast markers with timing labels, entry points highlighted
- Frequency + win rate + economy correlation per execute
- Side-by-side: "Their A-split vs. their B-execute — which is more successful?"
- **Playbook export:** One-page PDF per execute with diagram + stats

#### F8. Round Predictor Panel
- Pre-round probability bar: P(win) for each team given current state (Section 3.2)
- Predicted play style: most likely execute/strategy given economy + history
- Economy simulation: "If they save this round, next round they'll have ~4200 avg credits → 89% full buy → expect their A-split (41% usage on full buys)"
- **Calibration display:** Show model's calibration curve in methodology (judges see rigor)

#### F9. Self-Scouting Mode
- Predictability score per map (Section 3.5)
- Top predictable tendencies with specific numbers
- Side-by-side: "How you play vs. How opponents play this same situation"
- Suggested diversification with historical success rates of alternatives
- Alert system: flag tendencies that crossed the predictability threshold since last analysis

#### F10. Temporal Drift Timeline
- Change-point detection per opponent (Section 3.6)
- Timeline view with markers at detected shifts
- Hover detail: what changed, magnitude, before/after distributions
- Correlation with patch dates and roster changes where data available
- Staleness warning: "This scouting data is from 3 weeks ago — their style may have shifted"

### Tier 3: Stretch Goals

#### F11. Live Match Assistant
- WebSocket connection to GRID live feed during matches
- Real-time round-by-round prediction updates
- In-match anti-strat suggestions based on observed patterns so far in the series
- Economy tracking with next-round prediction

#### F12. Scouting Report Generator
- One-click PDF: "Generate report for [Team] on [Map]"
- Sections: team overview, key players, execute library, operator threats, anti-strat brief, predictability notes
- Designed for print: coaching meeting handout format
- Shareable within org (no auth required for PDF)

---

## 5. Technical Architecture

### 5.1 System Design
```
                     ┌────────────────────┐
                     │  GRID Open Access   │
                     │  (WebSocket/REST)   │
                     └────────┬───────────┘
                              │ JSON events
                              ▼
              ┌───────────────────────────────┐
              │     DATA PIPELINE (Python)     │
              │                               │
              │  httpx/websockets → parse →    │
              │  normalize → DuckDB writes     │
              │                               │
              │  Feature engineering:          │
              │  ├─ Player aggregates (SQL)    │
              │  ├─ Spatial KDE (scipy)        │
              │  ├─ Utility DBSCAN (sklearn)   │
              │  └─ Team sequences (custom)    │
              │                               │
              │  ML models:                   │
              │  ├─ Execute miner (DTW+HDBSCAN)│
              │  ├─ Round predictor (XGBoost)   │
              │  ├─ Op scorer (composite)      │
              │  └─ Anomaly detector (IForest)  │
              └───────────────┬───────────────┘
                              │ Materialized views + model artifacts
                              ▼
              ┌───────────────────────────────┐
              │     API LAYER (FastAPI)        │
              │                               │
              │  /teams, /players, /maps       │
              │  /heatmap?player=&map=&side=   │
              │  /utility-clusters?team=&map=  │
              │  /operator-profile?player=     │
              │  /executes?team=&map=          │
              │  /predict-round (POST)         │
              │  /anti-strat?team=&map=        │
              │  /self-scout?team=&map=        │
              │  /drift?team=                  │
              │  /report?team=&map= (PDF)      │
              │                               │
              │  Pydantic models, typed        │
              │  DuckDB connection pool        │
              └───────────────┬───────────────┘
                              │ JSON responses
                              ▼
              ┌───────────────────────────────┐
              │   DASHBOARD (Next.js + TS)     │
              │                               │
              │  deck.gl OrthographicView      │
              │  ├─ HeatmapLayer (kills/etc)   │
              │  ├─ ScatterplotLayer (events)   │
              │  ├─ PathLayer (execute arrows)  │
              │  └─ IconLayer (utility zones)   │
              │                               │
              │  React components:             │
              │  ├─ FilterBar (Zustand state)   │
              │  ├─ StatsPanel (tables+charts)  │
              │  ├─ AntiStratCards              │
              │  ├─ ExecuteLibrary              │
              │  ├─ PredictionBar               │
              │  └─ DriftTimeline               │
              │                               │
              │  Tailwind + Cloud9 theme       │
              │  Framer Motion transitions     │
              └───────────────────────────────┘
```

### 5.2 Stack Decisions (with rationale)

| Choice | Over | Why |
|---|---|---|
| **DuckDB** | PostgreSQL | Zero infra, columnar (perfect for OLAP aggregations), embedded, demo runs with no setup |
| **deck.gl** | D3 + SVG, Three.js | Purpose-built for geospatial overlays, WebGL HeatmapLayer handles 100K+ points, React integration |
| **XGBoost** | Neural net, logistic regression | Best-in-class for tabular prediction with <100 features, interpretable feature importances, fast inference |
| **HDBSCAN** | K-means, DBSCAN | No need to specify k, handles variable-density clusters (utility near choke points vs. open areas), noise-aware |
| **DTW** | Euclidean distance, edit distance | Handles temporal elasticity (same execute at different speeds), domain-standard for sequence comparison |
| **FastAPI** | Flask, Express | Pydantic validation, async, auto OpenAPI docs (judges can explore API), Python-native (same as ML code) |
| **Next.js** | Vite + React, SvelteKit | SSR for initial load, file-based routing, Vercel deploy in 1 click, proven at scale |
| **Zustand** | Redux, Context API | Minimal boilerplate for global filter state, no provider wrapping, works with deck.gl re-renders |

### 5.3 Performance Budget
| Metric | Target | How |
|---|---|---|
| Initial page load | <2s | Next.js SSR + code splitting, map images lazy-loaded |
| Heatmap render (10K points) | <200ms | deck.gl WebGL, data pre-aggregated to 5m grid cells |
| Filter change response | <100ms | Pre-computed materialized views in DuckDB, filtered server-side |
| Execute detection (full pipeline) | <30s offline | DTW computed pairwise on ~200 rounds per map, cached in DuckDB |
| API response (any endpoint) | <500ms | DuckDB in-process queries, no network hop to database |

---

## 6. UX / Design

### 6.1 Layout Architecture
```
┌──────────────────────────────────────────────────────┐
│  ◉ C9 TacticalEye     [Opponent ▾]  [Map ▾]  🔍    │
├──────────┬───────────────────────────────────────────┤
│          │                                           │
│  MODES   │            MAP CANVAS                     │
│          │         (deck.gl layers)                   │
│ ◉ Scout  │                                           │
│ ○ Execute│    [toggle: kills|deaths|util|FK]          │
│ ○ Predict│                                           │
│ ○ Self   │                                           │
│ ○ Drift  │───────────────────────────────────────────│
│ ○ Report │         INSIGHT PANEL                     │
│          │  (stats, anti-strat cards, predictions)    │
│          │                                           │
├──────────┴───────────────────────────────────────────┤
│ FILTER BAR                                           │
│ [Player ▾] [Agent ▾] [Side ▾] [Rounds ▾]            │
│ [Buy Type ▾] [Date Range ▾]  [Evidence: n≥12 ✓]     │
└──────────────────────────────────────────────────────┘
```

### 6.2 Design System
- **Palette:** Dark base (#0D1117), Cloud9 blue (#00AEEF) accent, semantic colors for layers (kills: red, deaths: gray, utility: amber, FK: cyan)
- **Typography:** Inter for UI, JetBrains Mono for stats/numbers (nod to sponsor)
- **Evidence visibility:** Every number shows its sample size. Every tendency shows its confidence interval. No stat appears without context.
- **Zero jargon:** "DBSCAN" → "recurring placement zones." "KDE" → "density heatmap." "Wilson CI" → "confidence range." ML internals never leak into UI.
- **State handling:** Empty states ("Select a team to begin"), loading skeletons, error boundaries, graceful degradation when data is sparse

### 6.3 Interaction Design
1. **Hover a heatmap region** → tooltip with zone stats, sample size, top players contributing
2. **Click a utility cluster** → expand card: frequency, round-type breakdown, counter-suggestion, example rounds
3. **Click an execute pattern** → animate arrows on map showing timing sequence, stats overlay
4. **Drag round range slider** → all panels update: see how tendencies change across the match
5. **Toggle self-scout** → same map, same overlays, but data source switches to Cloud9. Predictability warnings appear.

---

## 7. Submission Requirements & Winning Criteria

### Must Ship (non-negotiable for submission)
- [ ] Working deployed demo (Vercel frontend + Railway/Fly backend)
- [ ] Code repo with MIT license, clean README with setup instructions
- [ ] 3-min demo video (YouTube): scripted walkthrough showing a real scouting workflow
- [ ] Methodology writeup: data pipeline, feature engineering, ML models, validation approach
- [ ] Tooling doc: PyCharm (data pipeline + ML), WebStorm (dashboard), JetBrains Air/Junie (AI acceleration)
- [ ] Real GRID data, not synthetic (Riot Open Access)

### Must Execute to Win (technical differentiation)
- [ ] WebGL heatmaps via deck.gl (not SVG/CSS approximations)
- [ ] Execute pattern detection with DTW+HDBSCAN (team-level, not player-level)
- [ ] Round outcome predictor with calibrated probabilities (show calibration curve)
- [ ] Anti-strat engine with Wilson CIs and evidence gates
- [ ] Self-scouting mode with anomaly detection
- [ ] Temporal drift detection with change-point visualization
- [ ] Every stat shows sample size and confidence — no unqualified claims
- [ ] Polished UI: Cloud9 branding, loading states, empty states, responsive, no broken paths

### Bonus Prize ($1K): Best AI-Powered Workflow Story
- [ ] Screenshot log of JetBrains Air usage throughout development
- [ ] Before/after code comparisons: manual vs. AI-assisted
- [ ] Junie test generation and bug detection examples
- [ ] Quantified impact: "Air generated X% of boilerplate, Junie caught Y bugs before they shipped"

---

## 8. Build Timeline — Day-by-Day

### Week 1: Dec 23–29 (Data + Core Features)
| Day | Focus | Deliverable | Technique |
|---|---|---|---|
| **Mon 23** | GRID API access + project scaffolding | Monorepo: `/pipeline` (Python) + `/api` (FastAPI) + `/dashboard` (Next.js). DuckDB schema created. PyCharm + WebStorm configured. | GRID Open Access registration, DuckDB schema design |
| **Tue 24** | Data ingestion pipeline | 50+ VCT series ingested into DuckDB. All 5 raw tables populated. | httpx async client, JSON parsing, DuckDB bulk inserts |
| **Wed 25** | Feature engineering Layer 1-3 | Player stats materialized views, KDE heatmap data, economy features computed. FastAPI endpoints serving stats. | Gaussian KDE (scipy), SQL window functions, Pydantic response models |
| **Thu 26** | Map renderer + first heatmap | deck.gl `OrthographicView` rendering maps with `HeatmapLayer` overlay. Coordinate calibration per map. | deck.gl, affine transform calibration, React + Canvas |
| **Fri 27** | Full heatmap system + filter bar | All heatmap layers (kill/death/ability/FK) with player/agent/side/round filters. Zustand global state. | deck.gl multi-layer, Zustand, FastAPI query parameters |
| **Sat 28** | Utility clustering + Operator profiler | DBSCAN clusters on map, operator aggression scorer, hold angle visualization. | DBSCAN (ε=5m, min_samples=3), composite scoring, angular binning |
| **Sun 29** | Anti-strat engine v1 | Evidence-gated tendency mining, Wilson CIs, counter-play card generation. | Wilson score interval, template-based prescription, ranking by confidence × frequency |

### Week 2: Dec 30–Jan 5 (Differentiators + Polish)
| Day | Focus | Deliverable | Technique |
|---|---|---|---|
| **Mon 30** | Execute pattern miner | DTW pairwise similarity → HDBSCAN clustering → named execute library per team per map. | DTW (tslearn), HDBSCAN, sequence encoding |
| **Tue 31** | Execute visualization + playbook view | Animated arrows on map showing execute flow. Per-execute stats panel. | deck.gl `PathLayer` + `IconLayer`, Framer Motion |
| **Wed 1** | Round outcome predictor | XGBoost trained on historical rounds, isotonic calibration, FastAPI endpoint. | XGBoost, isotonic regression (sklearn), calibration curves |
| **Thu 2** | Prediction UI + economy simulator | Pre-round probability bar, predicted play style, economy what-if panel. | React components, conditional probability display |
| **Fri 3** | Self-scouting mode | Isolation forest on team fingerprints, KL divergence alerting, predictability score. | Isolation forest (sklearn), KL divergence (scipy), alerting logic |
| **Sat 4** | Temporal drift tracker | KS-test change-point detection, timeline visualization with markers. | Two-sample KS test (scipy), D3 timeline component |
| **Sun 5** | UI polish pass 1 | Loading skeletons, empty states, error boundaries, responsive layout, Cloud9 theme applied. | Tailwind, Framer Motion, React Suspense/ErrorBoundary |

### Week 3: Jan 6–12 (Ship It)
| Day | Focus | Deliverable | Technique |
|---|---|---|---|
| **Mon 6** | Scouting report PDF generator | One-click PDF export with diagrams, stats, anti-strat cards. | react-pdf or Puppeteer headless render |
| **Tue 7** | End-to-end testing + bug fixes | Full flow testing: ingest → compute → API → dashboard. Edge cases. | Manual testing, API integration tests |
| **Wed 8** | Deploy | Frontend on Vercel, API on Railway/Fly, pre-loaded DuckDB with real data. | Vercel CLI, Railway/Fly deployment, environment config |
| **Thu 9** | Demo video | 3-min scripted screencast: real scouting workflow end-to-end. | OBS recording, scripted walkthrough |
| **Fri 10** | Written submissions | Methodology writeup, tooling explanation, README polish. | Technical writing |
| **Sat 11** | AI workflow story | JetBrains Air/Junie case study with screenshots and metrics. | Documentation, before/after screenshots |
| **Sun 12** | Submit | Final check, Devpost submission before 12:30am IST Jan 13. | Devpost submission |

---

## 9. Risk Register

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| GRID Open Access has insufficient data coverage | Medium | High | Day 1 priority: pull data and assess volume. If <30 series available, supplement with VLR.gg-scraped match results for stats (positions won't be available). Worst case: generate synthetic data from real match structures. |
| DTW execute detection is too slow on large datasets | Low | Medium | Sakoe-Chiba band constrains to O(n·w) per pair. Pre-filter: only cluster attack rounds on the same map. Cache pairwise distances. Expected: ~200 rounds per team per map = 20K pairs, <30s. |
| XGBoost overfits on limited training data | Medium | Medium | Aggressive regularization (max_depth=4, min_child_weight=5, subsample=0.8). Cross-validate on temporal splits. Report honest metrics — judges respect rigor over perfect numbers. |
| deck.gl performance degrades with many layers | Low | Low | Level-of-detail: aggregate to grid cells when zoomed out, show individual events when zoomed in. Limit visible layers to 2 at a time. |
| 3 weeks isn't enough for all tiers | Medium | High | Tier system is the mitigation: Week 1 ships a working MVP, Week 2 adds differentiators, Week 3 polishes. If behind, cut Tier 3 entirely. Each tier is independently shippable. |
| Map coordinate calibration is off | Low | High | Use 3-point affine calibration per map. Validate by overlaying known positions (spike plant sites, spawn locations). Budget 2 hours per map for calibration. |
| Judges don't value ML complexity | Low | Medium | Every ML feature translates to a coach-facing insight. The methodology writeup shows the rigor; the dashboard shows the value. Never expose ML jargon in the UI. |

---

## 10. Methodology Writeup Outline (for submission)

This is what judges read to evaluate technical depth:

1. **Data Pipeline:** GRID Open Access → normalized schema → DuckDB. Event parsing, coordinate normalization, economy classification.
2. **Feature Engineering:** 5-layer feature hierarchy (player → spatial → economy → temporal → team). Explain each derived metric.
3. **Execute Detection:** DTW + HDBSCAN approach. Why DTW (temporal elasticity), why HDBSCAN (unknown k, noise-aware). Validation: cluster purity, assignment rate.
4. **Round Prediction:** XGBoost feature set, training protocol (temporal split), isotonic calibration. Show calibration curve. Report AUC-ROC, Brier score.
5. **Anti-Strat Confidence:** Wilson score intervals vs. naive CI. Evidence gating rationale. Example outputs.
6. **Self-Scouting:** Isolation forest + KL divergence approach. What "predictable" means mathematically.
7. **Limitations & Honesty:** Cast vs. landing positions, data delay, model uncertainty. Judges reward honesty.
8. **Tooling Story:** PyCharm for pipeline + ML, WebStorm for dashboard, Air for acceleration, Junie for testing.
