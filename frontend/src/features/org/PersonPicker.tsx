import { useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { api } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/TextField";

export interface PickedPerson { id: number; name: string }

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Finds one employee by name or title through the directory search. */
export function PersonPicker({
  label, value, onChange, excludeId, hint, emptyLabel = "Nobody chosen",
}: {
  label: string;
  value: PickedPerson | null;
  onChange: (p: PickedPerson | null) => void;
  excludeId?: number;
  hint?: string;
  emptyLabel?: string;
}) {
  const [text, setText] = useState("");
  const q = useDebounced(text.trim());
  const listId = useId();
  const search = useQuery({
    queryKey: ["org", "person-search", q],
    queryFn: () => api.employees({ q, limit: 6, offset: 0 }),
    enabled: q.length >= 2,
  });
  const results = (search.data?.items ?? []).filter((e) => e.id !== excludeId);

  return (
    <div className="flex flex-col gap-2">
      <TextField
        label={label}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Type a name or job title"
        autoComplete="off"
        aria-controls={listId}
        hint={hint}
      />
      <div id={listId} aria-live="polite">
        {q.length >= 2 && search.isPending && <p className="t-small text-muted">Searching…</p>}
        {search.isError && <p role="alert" className="t-small text-danger">The search did not load. Try again.</p>}
        {q.length >= 2 && search.isSuccess && results.length === 0 && (
          <p className="t-small text-muted">No one matches “{q}”.</p>
        )}
        {results.length > 0 && (
          <ul aria-label={`${label}: results`} className="divide-y divide-line overflow-hidden rounded-md border border-line">
            {results.map((e) => (
              <li key={e.id}>
                <button
                  type="button"
                  onClick={() => { onChange({ id: e.id, name: `${e.first_name} ${e.last_name}` }); setText(""); }}
                  className="flex w-full flex-col items-start px-3 py-2 text-left transition-colors duration-[var(--dur-fast)] hover:bg-sunken"
                >
                  <span className="t-body font-[550]">{e.first_name} {e.last_name}</span>
                  <span className="t-small text-muted">{e.job_title}, {e.department_name}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <p className="flex items-center gap-2 t-small text-muted">
        <span>Chosen:</span>
        {value ? (
          <>
            <strong className="font-[600] text-ink">{value.name}</strong>
            <Button type="button" variant="ghost" size="sm" onClick={() => onChange(null)} aria-label={`Clear ${label}`}>
              <X aria-hidden className="size-3.5" /> Clear
            </Button>
          </>
        ) : (
          <span>{emptyLabel}</span>
        )}
      </p>
    </div>
  );
}
