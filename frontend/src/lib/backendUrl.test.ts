import { describe, expect, it } from "vitest";

import { resolveBackendUrl } from "./backendUrl";

const hosted = new URL("https://app.example.invalid/chat");
const local = new URL("http://localhost:8080/");

describe("resolveBackendUrl", () => {
  it("accepts HTTPS and removes a trailing /api", () => {
    expect(resolveBackendUrl("https://api.example.invalid/api/", hosted)).toBe("https://api.example.invalid");
  });

  it("uses loopback HTTP only for local development", () => {
    expect(resolveBackendUrl("", local)).toBe("http://127.0.0.1:8001");
    expect(() => resolveBackendUrl("http://127.0.0.1:8001", hosted)).toThrow();
  });

  it.each(["http://203.0.113.7", "http://api.example.invalid", "https://user:pass@api.example.invalid"])(
    "rejects %s",
    (url) => {
      expect(() => resolveBackendUrl(url, hosted)).toThrow();
      expect(() => resolveBackendUrl(url, local)).toThrow();
    },
  );
});
