import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, clearStoredPoint, subscribeUnauthorized } from "../api/client";
import type { AuthCredentials, User } from "../types/api";

interface AuthValue {
  user: User | null;
  loading: boolean;
  loggingOut: boolean;
  login: (credentials: AuthCredentials) => Promise<void>;
  register: (credentials: AuthCredentials) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [loggingOut, setLoggingOut] = useState(false);

  useEffect(() => {
    let active = true;
    api.me().then((next) => { if (active) setUser(next); }).catch(() => {
      if (active) { setUser(null); clearStoredPoint(); }
    }).finally(() => { if (active) setLoading(false); });
    const unsubscribe = subscribeUnauthorized(() => {
      clearStoredPoint();
      setUser(null);
    });
    return () => { active = false; unsubscribe(); };
  }, []);

  const login = useCallback(async (credentials: AuthCredentials) => {
    clearStoredPoint();
    setUser(await api.login(credentials));
  }, []);
  const register = useCallback(async (credentials: AuthCredentials) => {
    clearStoredPoint();
    setUser(await api.register(credentials));
  }, []);
  const logout = useCallback(async () => {
    setLoggingOut(true);
    try {
      await api.logout();
    } catch {
      // Локальная сессия всё равно должна завершиться, даже если сервер недоступен.
    } finally {
      clearStoredPoint();
      setUser(null);
      setLoggingOut(false);
    }
  }, []);

  const value = useMemo(
    () => ({ user, loading, loggingOut, login, register, logout }),
    [user, loading, loggingOut, login, register, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth должен использоваться внутри AuthProvider");
  return context;
}
