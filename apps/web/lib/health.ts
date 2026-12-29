export type ConnectionStatus = "ready" | "unavailable";

export async function checkReadiness(
  baseUrl: string,
  request: typeof fetch = fetch,
): Promise<ConnectionStatus> {
  try {
    const response = await request(new URL("/ready", baseUrl), {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) return "unavailable";
    const data: unknown = await response.json();
    return typeof data === "object" && data !== null &&
      "status" in data && data.status === "ready" ? "ready" : "unavailable";
  } catch {
    return "unavailable";
  }
}
