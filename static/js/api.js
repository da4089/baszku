// JSON API wrapper. State-changing calls carry the X-Baszku header the
// server requires (a cross-site page cannot send it).

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function call(method, path, data) {
  const opts = { method, headers: { "Accept": "application/json" }, credentials: "same-origin" };
  if (method !== "GET") {
    opts.headers["Content-Type"] = "application/json";
    opts.headers["X-Baszku"] = "1";
    opts.body = JSON.stringify(data || {});
  }
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) {
    const err = new ApiError(res.status, (body && body.error) || `Request failed (${res.status})`);
    if (res.status === 401) window.dispatchEvent(new CustomEvent("baszku:unauthorized"));
    throw err;
  }
  return body;
}

export const api = {
  get: (path) => call("GET", path),
  post: (path, data) => call("POST", path, data),
};
