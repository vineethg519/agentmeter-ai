import { describe, expect, it, vi } from "vitest";
import { checkReadiness } from "./health";

describe("checkReadiness", () => {
  it("reports readiness", async () => {
    const request = vi.fn(async () => Response.json({ status: "ready" }));
    expect(await checkReadiness("http://api:8000", request)).toBe("ready");
  });
  it("handles non-200 responses", async () => {
    const request = vi.fn(async () => new Response("", { status: 503 }));
    expect(await checkReadiness("http://api:8000", request)).toBe("unavailable");
  });
  it("handles network failures", async () => {
    const request = vi.fn(async () => { throw new Error("offline"); });
    expect(await checkReadiness("http://api:8000", request)).toBe("unavailable");
  });
});
