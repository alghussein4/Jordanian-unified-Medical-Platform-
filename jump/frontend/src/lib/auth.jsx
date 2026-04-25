import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api, clearSession, getStoredUser, setSession } from "./api";

const AuthCtx = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(getStoredUser());
  const [ready, setReady] = useState(true);

  async function login(email, password) {
    const { data } = await api.post("/auth/login", { email, password });
    setSession({ access: data.access, refresh: data.refresh, user: data.user });
    setUser(data.user);
    return data.user;
  }

  function logout() {
    clearSession();
    setUser(null);
  }

  const value = useMemo(() => ({ user, ready, login, logout }), [user, ready]);
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth() {
  return useContext(AuthCtx);
}
