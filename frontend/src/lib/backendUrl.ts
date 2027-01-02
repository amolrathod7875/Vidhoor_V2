const isLoopback = (host: string) => ["localhost", "127.0.0.1", "[::1]"].includes(host);

export function resolveBackendUrl(configured: string, pageUrl: URL): string {
  const local = isLoopback(pageUrl.hostname);
  const candidate = configured.trim() || (local ? "http://127.0.0.1:8001" : pageUrl.origin);
  const url = new URL(candidate);
  const secure = url.protocol === "https:";
  const localHttp = local && url.protocol === "http:" && isLoopback(url.hostname);
  if ((!secure && !localHttp) || url.username || url.password || url.search || url.hash) {
    throw new Error("Configure an HTTPS backend URL. Only local development may use loopback HTTP.");
  }
  return url.href.replace(/\/$/, "").replace(/\/api$/i, "");
}

export const apiBaseUrl = () =>
  resolveBackendUrl(String(import.meta.env.VITE_API_BASE_URL || ""), new URL(window.location.href));
