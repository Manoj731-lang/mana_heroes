const TOKEN_KEY = "mh_auth_token";

export const getAuthToken = () => {
  try {
    return localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
};

export const setAuthToken = (token) => {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore storage errors
  }
};

const j = async (r) => {
  if (r.status === 204) return null;
  const text = await r.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch {}
  if (!r.ok) {
    const title = !data && text ? text.match(/<title>([^<]+)<\/title>/i)?.[1] : null;
    const msg = data?.detail
      || (data && typeof data === "object" ? Object.values(data).flat().join(" ") : null)
      || title
      || (r.status >= 500 && !text.trim() ? `Backend server unreachable (${r.status}). Make sure Django is running on http://127.0.0.1:8000.` : null)
      || `Request failed (${r.status})`;
    throw new Error(msg);
  }
  return data;
};

const authHeaders = (extra = {}) => {
  const token = getAuthToken();
  return token ? { ...extra, Authorization: `Token ${token}` } : extra;
};

const send = (method, url, body) =>
  fetch(url, {
    method,
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: body && JSON.stringify(body),
  }).then(j);

export const api = {
  get: (u) => fetch("/api" + u, { cache: "no-store", headers: authHeaders() }).then(j),
  post: (u, b) => send("POST", "/api" + u, b || {}),
  patch: (u, b) => send("PATCH", "/api" + u, b || {}),
  del: (u) => fetch("/api" + u, { method: "DELETE", headers: authHeaders() }).then(j),
};
