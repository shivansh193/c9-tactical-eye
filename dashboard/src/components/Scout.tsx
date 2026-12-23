"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { getJson, type Heatmap, type MapInfo, type Player, type Team } from "@/lib/api";
import { LAYERS, type LayerId } from "@/lib/layers";

// deck.gl needs a browser, so keep it out of the server render.
const MapCanvas = dynamic(() => import("./MapCanvas"), { ssr: false });

const MODES = ["Scout", "Execute", "Predict", "Self", "Drift", "Report"];
const control =
  "rounded border border-line bg-panel px-3 py-1.5 text-sm disabled:text-muted";

/** Loads a path; keeps the previous result on screen while the next one loads. */
function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string; data?: T; failed?: boolean }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    getJson<T>(path, controller.signal).then(
      (data) => setState({ path, data }),
      () => !controller.signal.aborted && setState({ path, failed: true }),
    );
    return () => controller.abort();
  }, [path]);
  const current = state?.path === path;
  return {
    data: path ? state?.data : undefined,
    loading: path !== null && !current,
    failed: current && !!state?.failed,
  };
}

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
  const [map, setMap] = useState("Ascent");
  const [team, setTeam] = useState("");
  const [layer, setLayer] = useState<LayerId>("kills");
  const [filters, setFilters] = useState(EMPTY);
  const set = (key: keyof typeof EMPTY) => (value: string) =>
    setFilters((f) => ({ ...f, [key]: value }));

  const maps = useApi<MapInfo[]>("/maps");
  const teams = useApi<Team[]>("/teams");
  const players = useApi<Player[]>(team ? `/players?team_id=${team}` : null);
  const agents = useApi<string[]>("/agents");

  const query = new URLSearchParams({ map, layer });
  if (team) query.set("team_id", team);
  const { player, ...rest } = filters;
  if (player) query.set("player_id", player);
  for (const [key, value] of Object.entries(rest)) if (value) query.set(key, value);
  const heat = useApi<Heatmap>(`/heatmap?${query}`);

  const image = maps.data?.find((m) => m.name === map)?.image;
  const active = LAYERS.find((l) => l.id === layer)!;
  const data = heat.failed ? undefined : heat.data;
  const teamName = teams.data?.find((t) => t.id === team)?.name;

  const playerName = players.data?.find((p) => p.id === filters.player)?.name;
  const subject = [teamName ?? "All teams", playerName].filter(Boolean).join(" / ");

  return (
    <div className="flex h-dvh min-h-[36rem] flex-col">
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <h1 className="mr-auto font-semibold">
          <span className="text-accent">C9</span> TacticalEye
        </h1>
        <Picker
          label="Team"
          value={team}
          all="All teams"
          onChange={(value) => {
            setTeam(value);
            set("player")("");
          }}
          options={(teams.data ?? []).map((t) => [t.id, t.name])}
        />
        <Picker
          label="Map"
          value={map}
          onChange={setMap}
          options={(maps.data ?? [{ name: map }]).map((m) => [m.name, m.name])}
        />
      </header>

      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <nav aria-label="Modes" className="border-line p-3 md:w-40 md:border-r">
          <ul className="flex flex-wrap gap-1 md:flex-col">
            {MODES.map((mode, i) => (
              <li
                key={mode}
                aria-current={i === 0 ? "page" : undefined}
                title={i === 0 ? undefined : "Not built yet"}
                className={`rounded px-3 py-1.5 text-sm ${i === 0 ? "bg-panel text-accent" : "text-muted opacity-60"}`}
              >
                {mode}
              </li>
            ))}
          </ul>
        </nav>

        <main className="flex min-h-0 flex-1 flex-col">
          <div role="group" aria-label="Layer" className="flex flex-wrap gap-2 p-3">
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

          <section aria-label="Map" className="relative min-h-0 flex-1">
            {image && (
              <MapCanvas
                key={map}
                image={image}
                cells={data?.cells ?? []}
                color={active.color}
                total={data?.events ?? 0}
              />
            )}
            <p
              role="status"
              className="pointer-events-none absolute inset-x-0 top-2 text-center text-sm text-muted"
            >
              {heat.failed || maps.failed
                ? "Couldn't load data. Check that the API is running and the database is loaded."
                : heat.loading
                  ? "Loading…"
                  : data?.events === 0
                    ? "No events match these filters."
                    : ""}
            </p>
          </section>

          <section aria-label="Sample" className="border-t border-line px-4 py-3 text-sm">
            {data ? (
              <p className={heat.loading ? "opacity-50" : ""}>
                <span className="text-muted">
                  {subject} on {map}:{" "}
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
        </main>
      </div>

      <footer className="flex flex-wrap items-center gap-2 border-t border-line p-3">
        <Picker
          label="Player"
          value={filters.player}
          all={team ? "All players" : "Pick a team for players"}
          disabled={!team}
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
        <Picker
          label="Side"
          value={filters.side}
          all="Both sides"
          onChange={set("side")}
          options={[["ATK", "Attack"], ["DEF", "Defence"]]}
        />
        <Picker
          label="Buy type"
          value={filters.buy_type}
          all="All buys"
          onChange={set("buy_type")}
          options={[["full", "Full"], ["force", "Force"], ["bonus", "Bonus"], ["eco", "Eco and pistol"]]}
        />
        {(["since", "until"] as const).map((key) => (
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
