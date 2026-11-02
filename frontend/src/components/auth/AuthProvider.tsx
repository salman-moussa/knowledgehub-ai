import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { getMe, getToken, login as loginRequest, setToken, UNAUTHORIZED_EVENT } from "../../api/client";
import { AuthContext, type AuthState } from "../../hooks/useAuth";
import type { User } from "../../types/api";

/**
 * Holds the signed-in user for the whole app (provided, Session 9). On start it checks a stored token with
 * GET /api/auth/me; a 401 from any request signs the user out. The backend still checks every request:
 * this state only decides what the UI shows.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(() => getToken() !== null);

  useEffect(() => {
    if (getToken() === null) return;
    let cancelled = false;
    getMe()
      .then((me) => {
        if (!cancelled) setUser(me);
      })
      .catch(() => {
        if (!cancelled) setToken(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const signOut = () => setUser(null);
    window.addEventListener(UNAUTHORIZED_EVENT, signOut);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, signOut);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    await loginRequest(email, password);
    setUser(await getMe());
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  const value = useMemo<AuthState>(() => ({ user, loading, login, logout }), [user, loading, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
