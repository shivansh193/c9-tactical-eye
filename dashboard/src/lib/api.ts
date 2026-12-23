const API_URL = process.env.API_URL ?? "http://localhost:8000";

export type Team = { id: string; name: string };

/** Returns null when the API is unreachable or has no database yet. */
export async function getJson<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(`${API_URL}${path}`, { cache: "no-store" });
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}
