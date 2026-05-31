import axios from "axios";

const ACCESS_KEY = "jump.access";
const REFRESH_KEY = "jump.refresh";
const USER_KEY = "jump.user";

export function getAccess() {
  return localStorage.getItem(ACCESS_KEY);
}
export function getRefresh() {
  return localStorage.getItem(REFRESH_KEY);
}
export function getStoredUser() {
  const raw = localStorage.getItem(USER_KEY);
  try { return raw ? JSON.parse(raw) : null; } catch { return null; }
}

export function setSession({ access, refresh, user }) {
  if (access) localStorage.setItem(ACCESS_KEY, access);
  if (refresh) localStorage.setItem(REFRESH_KEY, refresh);
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(USER_KEY);
}

export const api = axios.create({
  baseURL: "/api/v1",
  headers: { "Content-Type": "application/json" },
});

api.interceptors.request.use((config) => {
  const token = getAccess();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Read-only client config served by the backend (single source of truth for
// values the UI must agree with, e.g. the clinical-note length limit).
export async function fetchClientConfig() {
  const { data } = await api.get("/config/");
  return data;
}

let refreshing = null;
api.interceptors.response.use(
  (r) => r,
  async (error) => {
    const orig = error.config || {};
    if (error.response?.status === 401 && !orig._retried) {
      orig._retried = true;
      const refresh = getRefresh();
      if (!refresh) throw error;
      try {
        if (!refreshing) {
          refreshing = axios.post("/api/v1/auth/refresh", { refresh })
            .then((resp) => {
              setSession({ access: resp.data.access });
              return resp.data.access;
            })
            .finally(() => { refreshing = null; });
        }
        const newAccess = await refreshing;
        orig.headers = orig.headers || {};
        orig.headers.Authorization = `Bearer ${newAccess}`;
        return api.request(orig);
      } catch (_e) {
        clearSession();
        throw error;
      }
    }
    throw error;
  },
);
