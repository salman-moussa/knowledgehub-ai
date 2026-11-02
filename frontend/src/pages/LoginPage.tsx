import { type FormEvent, useState } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "../hooks/useAuth";

/** Sign-in form (provided, Session 9). The password goes only to POST /api/auth/login. */
export function LoginPage() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The server could not be reached. Try again.");
      setBusy(false);
    }
  }

  const field =
    "mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400";
  return (
    <main className="flex min-h-dvh items-center justify-center bg-slate-50 px-4 text-slate-900">
      <div className="w-full max-w-sm">
        <h1 className="text-lg font-semibold tracking-tight">KnowledgeHub</h1>
        <p className="mt-1 text-sm text-slate-500">Meridian Supply Co. Sign in with your work account.</p>
        <form
          onSubmit={(event) => void handleSubmit(event)}
          className="mt-6 space-y-4 rounded-lg border border-slate-200 bg-white p-5"
        >
          <label className="block text-sm font-medium text-slate-700">
            Email
            <input
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className={field}
            />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            Password
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className={field}
            />
          </label>
          <p aria-live="polite" className="min-h-5 text-sm text-red-700">
            {error}
          </p>
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 disabled:opacity-60"
          >
            {busy ? "Signing in..." : "Sign in"}
          </button>
        </form>
      </div>
    </main>
  );
}
