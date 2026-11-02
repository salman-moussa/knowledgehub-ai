import { createContext, useContext } from "react";
import type { User } from "../types/api";

export interface AuthState {
  /** The signed-in user, or null. */
  user: User | null;
  /** True while the stored token is being checked with GET /api/auth/me. */
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

export const AuthContext = createContext<AuthState | null>(null);

/** The signed-in user and the login/logout actions (provided by AuthProvider, Session 9). */
export function useAuth(): AuthState {
  const state = useContext(AuthContext);
  if (state === null) throw new Error("useAuth() must be used inside <AuthProvider>");
  return state;
}
