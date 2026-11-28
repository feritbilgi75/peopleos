import { NavLink } from "react-router";
import { useAuth } from "@/app/auth";
import { cn } from "@/lib/cn";

/** Switches between the three organisation views. Entries follow the caller's permissions. */
export function OrgNav() {
  const { can } = useAuth();
  const items = [
    { to: "/org", label: "Org chart", show: can("directory:read"), end: true },
    { to: "/org/positions", label: "Positions", show: can("org:read"), end: false },
    { to: "/org/headcount", label: "Headcount", show: can("headcount:read"), end: false },
  ].filter((i) => i.show);
  if (items.length < 2) return null;
  return (
    <nav aria-label="Organisation views" className="inline-flex max-w-full overflow-x-auto rounded-md border border-line bg-sunken p-0.5">
      {items.map((i) => (
        <NavLink
          key={i.to}
          to={i.to}
          end={i.end}
          className={({ isActive }) =>
            cn(
              "inline-flex h-8 shrink-0 items-center whitespace-nowrap rounded-sm px-3 t-small font-[550] transition-colors duration-[var(--dur-fast)]",
              isActive ? "bg-surface text-ink shadow-[0_0_0_1px_var(--color-line)]" : "text-muted hover:text-ink",
            )
          }
        >
          {i.label}
        </NavLink>
      ))}
    </nav>
  );
}
