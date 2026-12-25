"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import type {
  Cluster,
  Drift,
  ExecuteLibrary,
  Heatmap,
  MapInfo,
  Operator,
  Player,
  Profile,
  SelfScout,
  Team,
  Tendency,
  Uploads,
} from "@/lib/api";
import { SNAPSHOT_MODE } from "@/lib/api";
import {
  agentColor,
  heatLayers,
  LAYERS,
  markerLayers,
  pathLayers,
  type LayerId,
} from "@/lib/layers";
import { useApi } from "@/lib/useApi";
import AntiStratPanel from "./AntiStratPanel";
import DriftPanel from "./DriftPanel";
import ExecutePanel, { describe } from "./ExecutePanel";
import Matches from "./Matches";
import OperatorPanel from "./OperatorPanel";
import Predictor from "./Predictor";
import ReportPanel from "./ReportPanel";
import SelfPanel from "./SelfPanel";
import UtilityPanel, { when } from "./UtilityPanel";

// deck.gl needs a browser, so keep it out of the server render.
const MapCanvas = dynamic(() => import("./MapCanvas"), { ssr: false });

const MODES = ["Scout", "Execute", "Predict", "Self", "Drift", "Report"];
const VIEWS = [
  ["heatmap", "Heatmaps"],
  ["utility", "Utility spots"],
  ["operator", "Operators"],
  ["antistrat", "Anti-strat"],
] as const;
const MAX_SPOTS = 30;
const control =
  "rounded border border-line bg-panel px-3 py-1.5 text-sm disabled:text-muted";

function Picker(props: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
  all?: string;
  disabled?: boolean;
}) {
  return (
    <select
      aria-label={props.label}
      className={control}
      value={props.value}
      disabled={props.disabled}
      onChange={(e) => props.onChange(e.target.value)}
    >
      {props.all && <option value="">{props.all}</option>}
      {props.options.map(([value, label]) => (
        <option key={value} value={value}>
          {label}
        </option>
      ))}
    </select>
  );
}

const EMPTY = { player: "", agent: "", side: "", buy_type: "", since: "", until: "" };

export default function Scout() {
  const [view, setView] = useState<(typeof VIEWS)[number][0] | "execute" | "predict" | "self" | "drift" | "report">("heatmap");
  const [play, setPlay] = useState(0);
  const [spot, setSpot] = useState<number | null>(null);
  const [operator, setOperator] = useState("");
  const [map, setMap] = useState("Ascent");
  const [picked, setTeam] = useState<string | null>(null);
  const [layer, setLayer] = useState<LayerId>("kills");
  const [filters, setFilters] = useState(EMPTY);
  const set = (key: keyof typeof EMPTY) => (value: string) => {
    setSpot(null); // the ranking changes with the filters
    setPlay(0);
    setFilters((f) => ({ ...f, [key]: value }));
  };

  const teams = useApi<Team[]>("/teams");
  const uploads = useApi<Uploads>(SNAPSHOT_MODE ? null : "/uploads");
  // The snapshot opens on Cloud9. Invented data opens on the team that new matches feature.
  const opening = SNAPSHOT_MODE ? "Cloud9" : uploads.data?.sample ? "Cobalt Foxes" : null;
  const selectedTeam = picked ?? teams.data?.find((t) => t.name === opening)?.id ?? "";
  const maps = useApi<MapInfo[]>(
    SNAPSHOT_MODE
      ? selectedTeam
        ? `/maps?team_id=${encodeURIComponent(selectedTeam)}`
        : null
      : "/maps",
  );
  const players = useApi<Player[]>(!SNAPSHOT_MODE && selectedTeam ? `/players?team_id=${selectedTeam}` : null);
  const agents = useApi<string[]>(SNAPSHOT_MODE ? null : "/agents");
  const selectedMap =
    SNAPSHOT_MODE && !maps.loading && maps.data?.length && !maps.data.some((info) => info.name === map)
      ? maps.data[0].name
      : map;
  const teamMapReady =
    !SNAPSHOT_MODE || (!maps.loading && !!maps.data?.some((info) => info.name === selectedMap));

  // Operator and anti-strat views only take team, map, side and dates.
  const { player, agent, buy_type, side, since, until } = filters;
  const query = (extra: Record<string, string>) => {
    const all = { map: selectedMap, team_id: selectedTeam, side, since, until, ...extra };
    return new URLSearchParams(Object.entries(all).filter(([, value]) => value)).toString();
  };
  const narrow = { agent, buy_type, player_id: player };
  const heat = useApi<Heatmap>(
    view === "heatmap" && teamMapReady ? `/heatmap?${query({ ...narrow, layer })}` : null,
  );
  const utility = useApi<Cluster[]>(
    view === "utility" && selectedTeam && teamMapReady ? `/utility-clusters?${query(narrow)}` : null,
  );
  const operators = useApi<Operator[]>(
    view === "operator" && teamMapReady ? `/operators?${query({})}` : null,
  );
  const chosen = operators.data?.some((o) => o.player_id === operator) ? operator : "";
  const profile = useApi<Profile>(
    view === "operator" && chosen ? `/operator-profile?${query({ player_id: chosen })}` : null,
  );
  const antiStrat = useApi<Tendency[]>(
    view === "antistrat" && selectedTeam && teamMapReady ? `/anti-strat?${query({})}` : null,
  );
  const library = useApi<ExecuteLibrary>(
    view === "execute" && selectedTeam && teamMapReady ? `/executes?${query({ side: "" })}` : null,
  );
  const scout = useApi<SelfScout>(
    view === "self" && selectedTeam && teamMapReady ? `/self-scout?${query({})}` : null,
  );
  const drift = useApi<Drift>(
    view === "drift" && !SNAPSHOT_MODE && selectedTeam ? `/drift?team_id=${selectedTeam}` : null,
  );
  // Predict, Self and Drift fill the page instead of drawing on the map.
  const fullPage = view === "predict" || view === "self" || view === "drift" || view === "report";
  const request = {
    self: scout,
    drift,
    heatmap: heat,
    utility,
    operator: operators,
    antistrat: antiStrat,
    execute: library,
    predict: heat, // the predictor loads its own data
    report: heat,
  }[view];

  const image = maps.data?.find((m) => m.name === selectedMap)?.image;
  const active = LAYERS.find((l) => l.id === layer)!;
  const data = heat.data;
  const clusters = utility.data ?? [];
  const spots = clusters.slice(0, MAX_SPOTS);
  const tendencies = antiStrat.data ?? [];
  // Only tendencies tied to a place get a marker, numbered to match their card.
  const placed = tendencies.flatMap((t, index) =>
    t.x === null || t.y === null ? [] : [{ x: t.x, y: t.y, share: t.share, index }],
  );
  const steps = library.data?.executes[play]?.steps ?? [];
  const card = profile.data?.player_id === chosen ? profile.data : undefined;

  const layers =
    view === "execute"
      ? [
          ...pathLayers(steps),
          ...markerLayers(
            steps.map((step, i) => ({
              x: step.x,
              y: step.y,
              radius: 11,
              color: step.kind === "death" ? [120, 120, 130] : agentColor(step.agent ?? ""),
              label: `${i + 1}`,
            })),
            null,
            () => {},
          ),
        ]
      : view === "heatmap"
      ? heatLayers(data?.cells ?? [], active.color)
      : view === "utility"
        ? markerLayers(
            spots.map((c, i) => ({
              x: c.x,
              y: c.y,
              radius: 9 + 18 * c.share,
              color: agentColor(c.agent),
              label: `${i + 1}`,
            })),
            spot,
            setSpot,
          )
        : view === "antistrat"
          ? markerLayers(
              placed.map((t) => ({
                x: t.x,
                y: t.y,
                radius: 9 + 14 * t.share,
                color: [0, 174, 239],
                label: `${t.index + 1}`,
              })),
              placed.findIndex((t) => t.index === spot),
              (i) => setSpot(placed[i].index),
            )
          : markerLayers(
            (card?.spots ?? []).map((s, i) => ({
              x: s.x,
              y: s.y,
              radius: 10 + 25 * s.share,
              color: [255, 70, 85],
              label: `${i + 1}`,
            })),
            null,
            () => {},
          );
  const teamName = teams.data?.find((t) => t.id === selectedTeam)?.name;

  const playerName = players.data?.find((p) => p.id === filters.player)?.name;
  const subject = [teamName ?? (SNAPSHOT_MODE ? "Select a team" : "All teams"), playerName]
    .filter(Boolean)
    .join(" / ");

  return (
    <div className="flex h-dvh min-h-[36rem] flex-col">
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <h1 className="mr-auto font-semibold">
          <span className="text-accent">C9</span> TacticalEye
        </h1>
        <Picker
          label="Team"
          value={selectedTeam}
          all={SNAPSHOT_MODE ? undefined : "All teams"}
          onChange={(value) => {
            setTeam(value);
            setSpot(null);
            setPlay(0);
            set("player")("");
          }}
          options={(teams.data ?? []).map((t) => [t.id, t.name])}
        />
        <Picker
          label="Map"
          value={selectedMap}
          disabled={view === "drift"} // drift covers every map
          onChange={(value) => {
            setMap(value);
            setSpot(null);
            setPlay(0);
          }}
          options={(maps.data ?? [{ name: selectedMap }])
            // Only maps with matches, once the API has said which those are.
            .filter((m) => !uploads.data || uploads.data.maps.includes(m.name))
            .map((m) => [m.name, m.name])}
        />
        {uploads.data && uploads.data.mode !== "off" && <Matches uploads={uploads.data} map={selectedMap} />}
      </header>
      {uploads.data?.sample && (
        <p role="note" className="border-b border-line px-4 py-2 text-xs text-amber-400">
          Demo data: every team, player and match here is invented. The same app runs on real match
          feeds on your own machine.
        </p>
      )}
      {SNAPSHOT_MODE && (
        <p role="note" className="border-b border-line px-4 py-2 text-xs text-muted">
          Public snapshot: team, map, and side aggregates only. Player, agent, buy, and date filters
          are omitted; match-by-match Drift is unavailable. Heatmap cells with fewer than 2 events
          and timing bins with 1 kill are hidden.
        </p>
      )}

      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <nav aria-label="Modes" className="border-line p-3 md:w-40 md:border-r">
          <ul className="flex flex-wrap gap-1 md:flex-col">
            {MODES.map((mode) => {
              const current =
                mode === ({ execute: "Execute", predict: "Predict", self: "Self", drift: "Drift", report: "Report" }[view as string] ?? "Scout");
              const built =
                ["Scout", "Execute", "Predict", "Self", "Drift"].includes(mode) ||
                (mode === "Report" && !!uploads.data?.reports);
              const available = built && !(SNAPSHOT_MODE && mode === "Drift");
              return (
                <li key={mode}>
                  <button
                    type="button"
                    disabled={!available}
                    title={
                      !built
                        ? "Not built yet"
                        : SNAPSHOT_MODE && mode === "Drift"
                          ? "Unavailable: public snapshot omits match-level dates and identifiers"
                          : undefined
                    }
                    aria-current={current ? "page" : undefined}
                    onClick={() => {
                      setView(
                        mode === "Execute" ? "execute"
                          : mode === "Predict" ? "predict"
                            : mode === "Self" ? "self"
                              : mode === "Drift" ? "drift" : mode === "Report" ? "report" : "heatmap",
                      );
                      // Self-scouting is about us until another team is picked.
                      const us = teams.data?.find((t) => t.name === "Cloud9");
                      if (mode === "Self" && !selectedTeam && us) setTeam(us.id);
                      setSpot(null);
                    }}
                    className={`w-full rounded px-3 py-1.5 text-left text-sm ${current ? "bg-panel text-accent" : available ? "" : "text-muted opacity-60"}`}
                  >
                    {mode}
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>

        <main className="flex min-h-0 flex-1 flex-col">
          <div role="group" aria-label="View" className={view === "execute" || fullPage ? "hidden" : "flex flex-wrap gap-2 px-3 pt-3"}>
            {VIEWS.map(([id, label]) => (
              <button
                key={id}
                type="button"
                aria-pressed={id === view}
                onClick={() => {
                  setView(id);
                  setSpot(null);
                }}
                className={`border-b-2 px-2 pb-1 text-sm ${id === view ? "border-accent" : "border-transparent text-muted"}`}
              >
                {label}
              </button>
            ))}
          </div>

          <div role="group" aria-label="Layer" className={view === "heatmap" ? "flex flex-wrap gap-2 p-3" : "hidden"}>
            {LAYERS.map((l) => (
              <button
                key={l.id}
                type="button"
                aria-pressed={l.id === layer}
                onClick={() => setLayer(l.id)}
                className={`${control} flex items-center gap-2 ${l.id === layer ? "border-accent" : "text-muted"}`}
              >
                <span
                  className="size-2 rounded-full"
                  style={{ background: `rgb(${l.color.join(",")})` }}
                />
                {l.label}
              </button>
            ))}
          </div>

          {view === "report" && (
            <ReportPanel
              key={`${selectedTeam}-${selectedMap}-${uploads.data?.matches}`}
              map={selectedMap}
              team={selectedTeam}
              teamName={teamName}
            />
          )}
          {view === "predict" && (
            <Predictor map={selectedMap} team={selectedTeam} teams={teams.data ?? []} />
          )}
          {view === "self" && (
            <div className="min-h-0 flex-1 overflow-y-auto">
              <p role="status" className="p-4 text-sm text-muted empty:hidden">
                {!selectedTeam
                  ? "Select a team."
                  : scout.failed
                    ? SNAPSHOT_MODE
                      ? "Snapshot answer missing; regenerate the local snapshot before building."
                      : "Couldn't load data. Check that the API is running and the database is loaded."
                    : scout.loading
                      ? "Loading…"
                      : ""}
              </p>
              {selectedTeam && scout.data && (
                <SelfPanel report={scout.data} heading={`${teamName} on ${selectedMap}`} />
              )}
            </div>
          )}
          {view === "drift" && (
            <div className="min-h-0 flex-1 overflow-y-auto">
              <p role="status" className="p-4 text-sm text-muted empty:hidden">
                {!selectedTeam
                  ? "Select a team to see how its style has changed."
                  : drift.failed
                    ? SNAPSHOT_MODE
                      ? "Snapshot answer missing; regenerate the local snapshot before building."
                      : "Couldn't load data. Check that the API is running and the database is loaded."
                    : drift.loading
                      ? "Loading…"
                      : ""}
              </p>
              {selectedTeam && drift.data && (
                <DriftPanel key={selectedTeam} report={drift.data} heading={teamName ?? ""} />
              )}
            </div>
          )}
          <div className={fullPage ? "hidden" : "flex min-h-0 flex-1"}>
            <section aria-label="Map" className="relative min-w-0 flex-1">
              {image && !fullPage && (
                <MapCanvas
                  key={`${selectedMap}-${view === "heatmap"}`} // refit when the panel opens
                  image={image}
                  layers={layers}
                  tooltip={({ object }) => {
                    if (!object) return null;
                    if (view === "heatmap") {
                      const total = data?.events ?? 0;
                      const share = ((object[2] / total) * 100).toFixed(1);
                      return `${object[2]} of ${total.toLocaleString()} (${share}%) in this 2 m square`;
                    }
                    if (view === "execute") {
                      const step = steps.find((p) => p.x === object.x && p.y === object.y);
                      return step ? describe(step) : null;
                    }
                    const found = view === "utility" && clusters.find((c) => c.x === object.x && c.y === object.y);
                    return found
                      ? `${found.agent} ${found.ability}: ${found.rounds}/${found.agent_rounds} rounds, ${when(found.median_seconds)}`
                      : null;
                  }}
                />
              )}
              <p
                role="status"
                className="pointer-events-none absolute inset-x-0 top-2 text-center text-sm text-muted"
              >
                {request.failed || maps.failed
                  ? SNAPSHOT_MODE
                    ? "Snapshot answer missing; regenerate the local snapshot before building."
                    : "Couldn't load data. Check that the API is running and the database is loaded."
                  : (view === "utility" || view === "antistrat" || view === "execute") && !selectedTeam
                    ? "Select a team to see its habits."
                    : request.loading
                      ? "Loading…"
                      : (view === "heatmap" && data?.events === 0) ||
                          (view === "utility" && utility.data?.length === 0) ||
                          (view === "operator" && operators.data?.length === 0) ||
                          (view === "antistrat" && antiStrat.data?.length === 0) ||
                          (view === "execute" && library.data?.executes.length === 0)
                        ? "Nothing matches these filters."
                        : view === "execute" && SNAPSHOT_MODE
                          ? "Repeated team-pattern aggregates only; example-round identifiers and event paths are omitted."
                          : ""}
              </p>
            </section>
            {view !== "heatmap" && (
              <aside aria-label="Details" className={`${view === "antistrat" || view === "execute" ? "w-80" : "w-64"} shrink-0 overflow-y-auto border-l border-line p-2`}>
                {view === "execute" ? (
                  <ExecutePanel library={library.data} selected={play} onSelect={setPlay} />
                ) : view === "antistrat" ? (
                  <AntiStratPanel
                    tendencies={tendencies}
                    selected={spot}
                    onSelect={setSpot}
                    heading={`${teamName} on ${selectedMap}`}
                  />
                ) : view === "utility" ? (
                  <UtilityPanel clusters={clusters} selected={spot} onSelect={setSpot} />
                ) : (
                  <OperatorPanel
                    operators={operators.data ?? []}
                    selected={chosen}
                    onSelect={setOperator}
                    profile={card}
                    teamName={(id) => teams.data?.find((t) => t.id === id)?.name ?? ""}
                  />
                )}
              </aside>
            )}
          </div>

          {view === "heatmap" && (
          <section aria-label="Sample" className="border-t border-line px-4 py-3 text-sm">
            {data ? (
              <p className={heat.loading ? "opacity-50" : ""}>
                <span className="text-muted">
                  {subject} on {selectedMap}:{" "}
                </span>
                <span className="font-mono">{data.events.toLocaleString()}</span>{" "}
                {active.label.toLowerCase()} from{" "}
                <span className="font-mono">{data.rounds.toLocaleString()}</span> rounds on{" "}
                <span className="font-mono">{data.maps}</span> maps
                {data.rounds > 0 && (
                  <span className="text-muted">
                    {" "}
                    ({(data.events / data.rounds).toFixed(1)} per round with at least one)
                  </span>
                )}
                {data.maps > 0 && data.maps < 3 && (
                  <span className="ml-2 text-amber-400">⚠ limited data</span>
                )}
              </p>
            ) : (
              <p className="text-muted">Sample size appears here.</p>
            )}
          </section>
          )}
        </main>
      </div>

      <footer className={view === "predict" || view === "drift" || view === "report" ? "hidden" : "flex flex-wrap items-center gap-2 border-t border-line p-3"}>
        {!SNAPSHOT_MODE && (view === "heatmap" || view === "utility") && (
          <>
        <Picker
          label="Player"
          value={filters.player}
          all={selectedTeam ? "All players" : "Pick a team for players"}
          disabled={!selectedTeam}
          onChange={set("player")}
          options={(players.data ?? []).map((p) => [p.id, p.name])}
        />
        <Picker
          label="Agent"
          value={filters.agent}
          all="All agents"
          onChange={set("agent")}
          options={(agents.data ?? []).map((a) => [a, a])}
        />
          </>
        )}
        {view !== "execute" && (
        <Picker
          label="Side"
          value={filters.side}
          all="Both sides"
          onChange={set("side")}
          options={[["ATK", "Attack"], ["DEF", "Defence"]]}
        />
        )}
        {!SNAPSHOT_MODE && (view === "heatmap" || view === "utility") && (
        <Picker
          label="Buy type"
          value={filters.buy_type}
          all="All buys"
          onChange={set("buy_type")}
          options={[["full", "Full"], ["force", "Force"], ["bonus", "Bonus"], ["eco", "Eco and pistol"]]}
        />
        )}
        {!SNAPSHOT_MODE && (["since", "until"] as const).map((key) => (
          <label key={key} className="flex items-center gap-1 text-sm text-muted">
            {key === "since" ? "From" : "To"}
            <input
              type="date"
              className={`${control} [color-scheme:dark]`}
              value={filters[key]}
              onChange={(e) => set(key)(e.target.value)}
            />
          </label>
        ))}
        <button type="button" className={control} onClick={() => setFilters(EMPTY)}>
          Clear filters
        </button>
      </footer>
    </div>
  );
}
