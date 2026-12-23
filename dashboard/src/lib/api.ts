export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Team = { id: string; name: string };
export type Player = { id: string; name: string };
export type MapInfo = { name: string; image: string };
export type Heatmap = {
  cells: [number, number, number][];
  events: number;
  rounds: number;
  maps: number;
};

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { signal });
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
  last_run: string;
  areas: [string, number][];
  utility: [string, string, number][];
  steps: Step[];
  examples: {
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
