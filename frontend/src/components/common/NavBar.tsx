import { useAuth } from "../../hooks/useAuth";

interface NavLink {
  href: string;
  label: string;
}

/** The pages in the navigation. Links are plain anchors: App.tsx picks the page from the path. */
const LINKS: NavLink[] = [{ href: "/", label: "Chat" }];
/** Shown to editors and admins only. Hiding it is usability: the backend refuses everyone else (403). */
const ADMIN_LINK: NavLink = { href: "/admin", label: "Admin" };
/** Admins only (Session 10). The backend refuses everyone else with 403. */
const USAGE_LINK: NavLink = { href: "/admin/usage", label: "Usage" };

/** Page links, the signed-in user and Sign out (provided, Session 9). */
export function NavBar() {
  const { user, logout } = useAuth();
  if (user === null) return null;
  const here = window.location.pathname;
  const links = user.role === "admin" || user.role === "editor" ? [...LINKS, ADMIN_LINK] : [...LINKS];
  if (user.role === "admin") links.push(USAGE_LINK);
  return (
    <nav aria-label="Main" className="ml-auto flex shrink-0 items-center gap-1 text-sm">
      {links.map((link) => (
        <a
          key={link.href}
          href={link.href}
          aria-current={here === link.href ? "page" : undefined}
          className="rounded-md px-2 py-1 text-slate-600 hover:bg-slate-100 aria-[current=page]:font-medium aria-[current=page]:text-slate-900"
        >
          {link.label}
        </a>
      ))}
      <span className="mx-1 hidden max-w-48 truncate text-slate-500 md:inline" title={user.email}>
        {user.email} ({user.role})
      </span>
      <button
        type="button"
        onClick={logout}
        className="rounded-md px-2 py-1 text-slate-600 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-300"
      >
        Sign out
      </button>
    </nav>
  );
}
