import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "@/services/api";
import { SelectField } from "@/components/ui/Fields";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";

/** Server message for a failed action, or a plain fallback. */
export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

/** The current time, refreshed on an interval. Shows elapsed time; it moves nothing on screen. */
export function useNow(everyMs = 30_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(id);
  }, [everyMs]);
  return now;
}

export function Status({ map, value }: { map: Record<string, { label: string; tone: Tone }>; value: string }) {
  const s = map[value] ?? { label: value, tone: "neutral" as Tone };
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

/** An inline message under a form when the server refuses the action. */
export function FormMessage({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
      {children}
    </p>
  );
}

/** Find a person by name, then choose them from a list. Used by HR screens. */
export function EmployeePicker({
  value,
  onChange,
  label = "Person",
  hint,
}: {
  value: number | null;
  onChange: (id: number | null) => void;
  label?: string;
  hint?: string;
}) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<{ value: string; label: string } | null>(null);
  const found = useQuery({
    queryKey: ["time", "people", q],
    queryFn: () => api.employees({ q: q.trim() || undefined, limit: 30, offset: 0 }),
    staleTime: 30_000,
  });
  const items = found.data?.items ?? [];
  const options = items.map((e) => ({ value: String(e.id), label: `${e.first_name} ${e.last_name}, ${e.job_title}` }));
  // Keep the chosen person in the list while the search changes under them.
  if (value !== null && chosen && String(value) === chosen.value && !options.some((o) => o.value === chosen.value)) options.unshift(chosen);
  return (
    <div className="flex flex-col gap-3">
      <TextField
        label={`Find ${label.toLowerCase()}`}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Type a name or job title"
        hint={hint}
        autoComplete="off"
      />
      <SelectField
        label={label}
        value={value === null ? "" : String(value)}
        onChange={(e) => {
          const picked = options.find((o) => o.value === e.target.value) ?? null;
          setChosen(picked);
          onChange(picked ? Number(picked.value) : null);
        }}
        placeholder={found.isPending ? "Loading people…" : items.length === 0 ? "No one matches" : "Choose a person"}
        options={options}
        disabled={found.isPending && options.length === 0}
      />
    </div>
  );
}
