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
