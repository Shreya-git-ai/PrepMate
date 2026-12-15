import { describe, expect, it } from "vitest";

import { resolveApiBaseUrl } from "./api";

describe("API base URL", () => {
  it("uses localhost only for development when no URL is configured", () => {
    expect(resolveApiBaseUrl(undefined, true)).toBe("http://127.0.0.1:8000");
  });

  it("does not silently target localhost in production", () => {
    expect(resolveApiBaseUrl(undefined, false)).toBe("");
  });

  it("normalizes a configured URL", () => {
    expect(resolveApiBaseUrl("  https://api.example.test///  ", false)).toBe(
      "https://api.example.test",
    );
  });
});
