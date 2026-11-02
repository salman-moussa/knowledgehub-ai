import type { ReactElement } from "react";
import { AuthProvider } from "./components/auth/AuthProvider";
import { Spinner } from "./components/common/Spinner";
import { useAuth } from "./hooks/useAuth";
import { AdminPage } from "./pages/AdminPage";
import { ChatPage } from "./pages/ChatPage";
import { LoginPage } from "./pages/LoginPage";
import { UsagePage } from "./pages/UsagePage";

/** The pages by path. Unknown paths show the chat. The dev server answers every path with index.html. */
const ROUTES: Record<string, () => ReactElement> = {
  "/": ChatPage,
  "/admin": AdminPage,
  "/admin/usage": UsagePage,
};

function Pages() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-slate-50">
        <Spinner label="Checking your session" />
      </div>
    );
  }
  if (user === null) return <LoginPage />;
  const Page = ROUTES[window.location.pathname] ?? ChatPage;
  return <Page />;
}

export default function App() {
  return (
    <AuthProvider>
      <Pages />
    </AuthProvider>
  );
}
