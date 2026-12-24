"use client";

import { useState } from "react";
import type { ModelReport, Prediction, RoundPlan, Team } from "@/lib/api";
import { SNAPSHOT_MODE } from "@/lib/api";
import { useApi } from "@/lib/useApi";

const percent = (value: number) => `${Math.round(value * 100)}%`;
const control = "rounded border border-line bg-panel px-2 py-1 text-sm";

const START = {
  atk_loadout: 4200, def_loadout: 4200, atk_score: 3, def_score: 3, atk_streak: 1,
  atk_operators: 0, def_operators: 0, atk_ult_points: 20, def_ult_points: 20,
};
type State = typeof START;

const PRESETS: { id: string; label: string; state: State }[] = [
  { id: "standard", label: "Standard full buy", state: START },
  {
    id: "attack_economy",
    label: "Attack economy disadvantage",
    state: {
      atk_loadout: 1800, def_loadout: 4200, atk_score: 2, def_score: 5, atk_streak: -2,
      atk_operators: 0, def_operators: 1, atk_ult_points: 10, def_ult_points: 20,
    },
  },
  {
    id: "attack_advantage",
    label: "Attack economy advantage",
    state: {
      atk_loadout: 5000, def_loadout: 3500, atk_score: 6, def_score: 2, atk_streak: 3,
      atk_operators: 1, def_operators: 0, atk_ult_points: 30, def_ult_points: 15,
    },
  },
];

// label, min, max, step
const INPUTS: [keyof State, string, number, number, number][] = [
  ["atk_loadout", "Attack loadout per player", 200, 6000, 100],
  ["def_loadout", "Defence loadout per player", 200, 6000, 100],
  ["atk_score", "Attack score", 0, 14, 1],
  ["def_score", "Defence score", 0, 14, 1],
  ["atk_streak", "Attack streak (+ wins, − losses)", -8, 8, 1],
  ["atk_operators", "Attack Operators", 0, 2, 1],
  ["def_operators", "Defence Operators", 0, 2, 1],
  ["atk_ult_points", "Attack ultimate points (team)", 0, 40, 1],
  ["def_ult_points", "Defence ultimate points (team)", 0, 40, 1],
];

function counts(values: Record<string, number>) {
  const total = Object.values(values).reduce((a, b) => a + b, 0);
  if (total === 0) return "no data";
  return Object.entries(values)
    .sort((a, b) => b[1] - a[1])
    .map(([name, n]) => `${name} ${n}/${total}`)
    .join(", ");
}

function Calibration({ report }: { report: ModelReport }) {
  const x = (v: number) => 24 + v * 170;
  const y = (v: number) => 180 - v * 170;
  const points = report.calibration.filter((c) => c.rounds >= 30);
  return (
    <svg viewBox="0 0 200 200" className="w-56" role="img" aria-label="Calibration curve">
      <path d={`M${x(0)} ${y(1)}V${y(0)}H${x(1)}`} fill="none" stroke="#30363d" />
      <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke="#8b949e" strokeDasharray="4" />
      <polyline
        points={points.map((c) => `${x(c.predicted)},${y(c.actual)}`).join(" ")}
        fill="none"
        stroke="#00aeef"
        strokeWidth="2"
      />
      {points.map((c) => (
        <circle key={c.predicted} cx={x(c.predicted)} cy={y(c.actual)} r="3" fill="#00aeef">
          <title>{`Said ${percent(c.predicted)}, happened ${percent(c.actual)} (${c.rounds} rounds)`}</title>
        </circle>
      ))}
      <text x="110" y="196" textAnchor="middle" fontSize="9" fill="#8b949e">Estimate</text>
      <text x="10" y="95" textAnchor="middle" fontSize="9" fill="#8b949e" transform="rotate(-90 10 95)">
        What happened
      </text>
    </svg>
  );
}

export default function Predictor({ map, team, teams }: { map: string; team: string; teams: Team[] }) {
  const [state, setState] = useState<State>(START);
  const [presetId, setPresetId] = useState("standard");
  const [side, setSide] = useState("ATK");
  const [buy, setBuy] = useState("full");

  const fixedState = PRESETS.find((preset) => preset.id === presetId)!.state;
  const inputs = SNAPSHOT_MODE ? fixedState : state;
  const query = new URLSearchParams({ map });
  for (const [key, value] of Object.entries(inputs)) query.set(key, String(value));
  const prediction = useApi<Prediction>(`/predict-round?${query}`);
  const report = useApi<ModelReport>("/model");
  const plan = useApi<RoundPlan>(
    team ? `/round-plan?${new URLSearchParams({ map, team_id: team, side, buy_type: buy })}` : null,
  );
  const p = prediction.data;
  const r = report.data;
  const h = plan.data;

  return (
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 text-sm">
      {prediction.failed && (
        <p role="status" className="text-amber-400">
          {SNAPSHOT_MODE
            ? "No saved estimate for this map and preset."
            : "No estimate. Check the API is running and the model has been trained."}
        </p>
      )}

      <section aria-label="Estimate">
        <div className="flex justify-between">
          <span>
            Attack <span className="font-mono text-xl">{p ? percent(p.attack_win) : "–"}</span>
          </span>
          <span>
            <span className="font-mono text-xl">{p ? percent(1 - p.attack_win) : "–"}</span> Defence
          </span>
        </div>
        <div className="mt-1 flex h-3 overflow-hidden rounded bg-line">
          <div className="bg-red-500" style={{ width: percent(p?.attack_win ?? 0.5) }} />
          <div className="flex-1 bg-accent" />
        </div>
        {p && (
          <p className="mt-1 text-muted">
            On {map}, {p.pistol ? "pistol round" : `${p.atk_buy} buy against ${p.def_buy} buy`}.{" "}
            {p.similar_attack_win === null
              ? "No past rounds like this to compare."
              : `In ${p.similar_rounds.toLocaleString()} past rounds like this, attack won ${percent(p.similar_attack_win)} (likely ${percent(p.similar_low)}–${percent(p.similar_high)}).`}
          </p>
        )}
        <p className="text-muted">The estimate does not know which teams are playing.</p>
      </section>

      {SNAPSHOT_MODE ? (
        <section aria-label="Fixed round scenarios" className="rounded border border-line p-3">
          <label className="block">
            <span className="mr-2 text-muted">Precomputed scenario</span>
            <select
              aria-label="Precomputed scenario"
              className={control}
              value={presetId}
              onChange={(e) => setPresetId(e.target.value)}
            >
              {PRESETS.map((preset) => (
                <option key={preset.id} value={preset.id}>{preset.label}</option>
              ))}
            </select>
          </label>
          <dl className="mt-3 grid gap-x-6 gap-y-1 sm:grid-cols-2">
            {INPUTS.map(([key, label]) => (
              <div key={key} className="flex justify-between gap-2">
                <dt className="text-muted">{label}</dt>
                <dd className="font-mono">{inputs[key]}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 text-xs text-muted">
            Public snapshot estimates are saved for these three fixed input combinations only.
            Arbitrary slider values are not available.
          </p>
        </section>
      ) : (
        <section aria-label="Round state" className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          {INPUTS.map(([key, label, min, max, step]) => (
            <label key={key} className="block">
              <span className="flex justify-between">
                <span className="text-muted">{label}</span>
                <span className="font-mono">{state[key]}</span>
              </span>
              <input
                type="range"
                className="w-full accent-[#00aeef]"
                min={min}
                max={max}
                step={step}
                value={state[key]}
                onChange={(e) => setState((s) => ({ ...s, [key]: Number(e.target.value) }))}
              />
            </label>
          ))}
        </section>
      )}

      <section aria-label="Team history" className="rounded border border-line p-3">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <h2 className="mr-auto font-semibold">
            What {teams.find((t) => t.id === team)?.name ?? "a team"} usually does on {map}
          </h2>
          <select aria-label="Their side" className={control} value={side} onChange={(e) => setSide(e.target.value)}>
            <option value="ATK">on attack</option>
            <option value="DEF">on defence</option>
          </select>
          <select aria-label="Their buy" className={control} value={buy} onChange={(e) => setBuy(e.target.value)}>
            <option value="full">on a full buy</option>
            <option value="force">on a force buy</option>
            <option value="bonus">on a bonus round</option>
            <option value="eco">on an eco or pistol</option>
          </select>
        </div>
        {!team ? (
          <p className="text-muted">Pick a team at the top.</p>
        ) : !h ? (
          <p className="text-muted">Loading…</p>
        ) : h.rounds === 0 ? (
          <p className="text-muted">No rounds like this.</p>
        ) : (
          <ul className="space-y-1">
            <li>
              Won {h.wins} of {h.rounds} rounds
              {h.rounds < 12 && <span className="text-amber-400"> · ⚠ limited data</span>}
            </li>
            {side === "ATK" && <li>Plants by site: {counts(h.sites)}</li>}
            {h.patterns.length > 0 && (
              <li>
                Most used patterns:{" "}
                {h.patterns.map(([name, n]) => `${name} (${n})`).join(", ")}
              </li>
            )}
            <li>
              Had an Operator in {h.operator_rounds} of {h.rounds}
            </li>
            <li>Next buy if they win: {counts(h.next_buy_after_win)}</li>
            <li>Next buy if they lose: {counts(h.next_buy_after_loss)}</li>
          </ul>
        )}
      </section>

      {r && (
        <section aria-label="How good is the estimate" className="rounded border border-line p-3">
          <h2 className="font-semibold">How good is the estimate?</h2>
          <p className="text-muted">
            Tested on {r.rounds.test.toLocaleString()} rounds from {r.test_from} onwards that it
            never saw. It ranks a winning round above a losing one{" "}
            {(r.model.auc * 100).toFixed(1)}% of the time; loadout money alone manages{" "}
            {(r.money_only.auc * 100).toFixed(1)}%. On the chart, closer to the dashed line is better.
          </p>
          <Calibration report={r} />
        </section>
      )}
    </div>
  );
}
