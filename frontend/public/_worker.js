// Cloudflare Pages advanced-mode worker.
// Serves the built React dashboard from Pages assets and proxies API/health
// requests to the Azure VM backend so the app works from *.pages.dev.
const BACKEND = "https://172.128.34.71.sslip.io";

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/health/")) {
      const target = new URL(url.pathname + url.search, BACKEND);
      const headers = new Headers(request.headers);

      // The backend requires same-origin mutations. Present the request as if
      // it originated from the backend hostname.
      headers.set("Origin", BACKEND);
      headers.delete("host");

      const init = { method: request.method, headers };
      if (request.method !== "GET" && request.method !== "HEAD") {
        init.body = request.body;
      }

      return fetch(target, init);
    }

    return env.ASSETS.fetch(request);
  },
};
