export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
export const SNAPSHOT_MODE = process.env.NEXT_PUBLIC_SNAPSHOT === "1";

export function snapshotFile(path: string): string {
  const url = new URL(path, "http://tacticaleye.invalid");
  const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
  const entries = [...url.searchParams.entries()].sort(([keyA, valueA], [keyB, valueB]) =>
    compare(keyA, keyB) || compare(valueA, valueB),
  );
  const encode = (value: string) =>
    encodeURIComponent(value)
      .replace(/[!'()*]/g, (char) => `%${char.charCodeAt(0).toString(16).toUpperCase()}`)
      .replaceAll("%20", "+");
  const query = entries
    .map(([key, value]) => `${encode(key)}=${encode(value)}`)
    .join("&")
    .replaceAll("%", "~");
  return `/snapshot${url.pathname}${query ? `__${query}` : ""}.json`;
}

export type Team = { id: string; name: string };
export type Player = { id: string; name: string };
export type MapInfo = { name: string; image: string };
export type Heatmap = {
  cells: [number, number, number][];
  events: number;
  rounds: number;
  maps: number;
};

export type Uploads = {
  mode: "off" | "local" | "sandbox";
  sample: boolean;
  matches: number;
  added: number;
  max_bytes: number;
  reports: boolean;
  maps: string[];
};
export type Added = { series_id: string; date: string; teams: string[]; maps: string[]; rounds: number };

// Identifies this browser's private copy of the data on a public server.
let visitor = "";
function sandbox(): string {
  if (visitor) return visitor;
  try {
    visitor = localStorage.getItem("sandbox") ?? "";
  } catch {}
  if (!visitor) {
    const hex = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
    visitor = hex.replace(/^(.{8})(.{4})(.{4})(.{4})/, "$1-$2-$3-$4-");
    try {
      localStorage.setItem("sandbox", visitor);
    } catch {}
  }
  return visitor;
}

// Bumped whenever the data changes, so that every open view fetches again.
let revision = 0;
const listeners = new Set<() => void>();
export const dataRevision = () => revision;
export function onDataChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  const request = () =>
    fetch(`${API_URL}${path}`, { ...init, headers: { "X-Sandbox": sandbox() } });
  let response = await request();
  // A serverless host answers 503 while a new instance starts. Reads are safe to repeat.
  for (let wait = 2; wait <= 8 && response.status === 503 && !init?.method; wait *= 2) {
    await new Promise((resolve) => setTimeout(resolve, wait * 1000));
    response = await request();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Failed (${response.status})`);
  }
  return (await response.json()) as T;
}

async function change<T>(path: string, init: RequestInit): Promise<T> {
  const result = await send<T>(path, init);
  revision += 1;
  listeners.forEach((listener) => listener());
  return result;
}

/** Uploads a match feed, or without a file asks the server to invent one. */
export const addMatch = (file: File | null, map: string) =>
  change<Added>(file ? "/matches" : `/matches/sample?map=${encodeURIComponent(map)}`, {
    method: "POST",
    body: file,
  });
export type Report = { text: string; cached: boolean; model: string };
export const writeReport = (map: string, team: string) =>
  send<Report>(`/report?${new URLSearchParams({ map, team_id: team })}`, { method: "POST" });
export const resetMatches = () => change<Uploads>("/sandbox", { method: "DELETE" });
export const sampleFileUrl = (map: string) =>
  `${API_URL}/matches/sample-file?map=${encodeURIComponent(map)}`;

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  if (!SNAPSHOT_MODE) return send<T>(path, { signal });
  const response = await fetch(snapshotFile(path), { signal });
  if (!response.ok) throw new Error(`${path} returned ${response.status}`);
  return (await response.json()) as T;
}

export type Cluster = {
  agent: string;
  ability: string;
  slot: string | null;
  side: "ATK" | "DEF";
  x: number;
  y: number;
  casts: number;
  rounds: number;
  agent_rounds: number;
  share: number;
  low: number;
  high: number;
  enough_data: boolean;
  median_seconds: number;
  by_buy: Record<string, number>;
};

export type Operator = {
  player_id: string;
  name: string;
  team_id: string;
  rounds: number;
  kills: number;
  enough_data: boolean;
  aggression: number | null;
  style: string | null;
  threat: "High" | "Medium" | "Low" | null;
};

export type Profile = Operator & {
  scores: {
    timing: number;
    diversity: number;
    repositioning: number | null;
    first_kill: number;
  } | null;
  first_kill_rate: number;
  first_kill_low: number;
  first_kill_high: number;
  median_kill_seconds: number | null;
  timing_histogram: number[];
  spots: { x: number; y: number; kills: number; share: number; first_kills: number }[];
  buy_rounds: Record<string, [number, number]>;
};

export type Tendency = {
  kind: "utility" | "site" | "operator" | "pistol_loss" | "opening";
  side: "ATK" | "DEF";
  title: string;
  counter: string;
  hits: number;
  trials: number;
  share: number;
  low: number;
  high: number;
  confidence: "high" | "medium" | "limited";
  recent_hits: number;
  recent_trials: number;
  by_buy: Record<string, [number, number]>;
  x: number | null;
  y: number | null;
};

export type Step = {
  x: number;
  y: number;
  seconds: number;
  kind: "cast" | "kill" | "death";
  player: string;
  agent: string | null;
  ability: string | null;
  area: string;
};

export type Execute = {
  name: string;
  site: string | null;
  rounds: number;
  share: number;
  wins: number;
  planted: number;
  median_plant_seconds: number | null;
  by_buy: Record<string, number>;
  last_run?: string;
  areas: [string, number][];
  utility: [string, string, number][];
  steps?: Step[];
  examples?: {
    series_id: string;
    game_number: number;
    round_num: number;
    date: string;
    won: boolean;
  }[];
};

export type ExecuteLibrary = {
  executes: Execute[];
  attack_rounds: number;
  analysed: number;
  assigned: number;
};

export type Prediction = {
  attack_win: number;
  atk_buy: string;
  def_buy: string;
  pistol: boolean;
  similar_rounds: number;
  similar_attack_win: number | null;
  similar_low: number;
  similar_high: number;
};

export type RoundPlan = {
  rounds: number;
  wins: number;
  sites: Record<string, number>;
  patterns: [string, number][];
  operator_rounds: number;
  next_buy_after_win: Record<string, number>;
  next_buy_after_loss: Record<string, number>;
};

export type ModelReport = {
  rounds: { fit: number; stop: number; test: number };
  test_from: string;
  model: { auc: number; brier: number };
  money_only: { auc: number; brier: number };
  coin_flip_brier: number;
  calibration: { predicted: number; actual: number; rounds: number }[];
};

export type Choice = {
  kind: string;
  side: "ATK" | "DEF" | null;
  title: string;
  trials: number;
  percentile: number | null;
  teams: number;
  options: {
    name: string;
    hits: number;
    share: number;
    wins: number;
    field_share: number | null;
  }[];
};
export type SelfScout = {
  score: number | null;
  maps: number;
  rounds: number;
  choices: Choice[];
  spots: {
    side: "ATK" | "DEF";
    agent: string;
    ability: string;
    area: string;
    hits: number;
    trials: number;
    share: number;
    wins: number;
    field_share: number | null;
    alternatives: [string, number][];
  }[];
  changes: {
    title: string;
    side: "ATK" | "DEF";
    option: string;
    before_hits: number;
    before_trials: number;
    recent_hits: number;
    recent_trials: number;
    kl: number;
  }[];
};

export type Drift = {
  matches: {
    series_id: string;
    date: string;
    opponent: string | null;
    maps: string[];
    joined: string[];
    left: string[];
  }[];
  shifts: {
    index: number;
    date: string;
    moves: {
      habit: string;
      unit: "rate" | "seconds";
      before: number;
      after: number;
      before_values: number[];
      after_values: number[];
    }[];
    joined: string[];
    left: string[];
    new_patches: string[];
  }[];
  latest: string | null;
  days_since: number | null;
  enough: boolean;
};
