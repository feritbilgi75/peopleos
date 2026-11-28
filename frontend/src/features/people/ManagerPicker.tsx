import { useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/cn";
import { useDebounced } from "./useDebounced";

export interface PickedPerson {
  id: number;
  label: string;
  detail?: string;
}

/**
 * Search-as-you-type picker for one colleague (the manager). Small ARIA combobox:
 * type to search, Arrow keys move, Enter picks, Escape closes. Terminated people never
 * appear because the directory search leaves them out.
 */
export function ManagerPicker({
  label, value, onChange, error, hint, excludeId,
}: {
  label: string;
  value: PickedPerson | null;
  onChange: (p: PickedPerson | null) => void;
  error?: string;
  hint?: ReactNode;
  /** The person being edited cannot be their own manager. */
  excludeId?: number;
}) {
  const uid = useId();
  const inputId = `${uid}-input`;
  const listId = `${uid}-list`;
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const term = useDebounced(text.trim(), 250);
  const searching = term.length >= 2;
  const search = useQuery({
    queryKey: ["people-search", term],
    queryFn: () => api.employees({ q: term, limit: 8, offset: 0 }),
    enabled: searching,
    staleTime: 30_000,
  });
  const results = (search.data?.items ?? []).filter((p) => p.id !== excludeId);
  const current = Math.min(active, Math.max(results.length - 1, 0));
  const waiting = text.trim() !== term || search.isFetching;
  const showPopup = open && text.trim().length >= 2;
  const describedBy = [error && `${inputId}-error`, hint && `${inputId}-hint`].filter(Boolean).join(" ") || undefined;

  const pick = (i: number) => {
    const p = results[i];
    if (!p) return;
    onChange({ id: p.id, label: `${p.first_name} ${p.last_name}`, detail: p.job_title });
    setText("");
    setOpen(false);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) return setOpen(true);
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive(Math.min(Math.max(current + step, 0), Math.max(results.length - 1, 0)));
    } else if (e.key === "Enter" && showPopup) {
      e.preventDefault(); // never submit the form while a list is open
      if (!waiting) pick(current);
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    }
  };

  if (value) {
    return (
      <div className="flex flex-col gap-1.5">
        <span className="t-small font-[550] text-ink">{label}</span>
        <div className="flex min-h-10 items-center justify-between gap-2 rounded-md border border-line-strong bg-surface py-1 pl-3 pr-1">
          <span className="min-w-0 t-body">
            <span className="font-[560]">{value.label}</span>
            {value.detail && <span className="text-muted">, {value.detail}</span>}
          </span>
          <Button type="button" variant="ghost" size="sm" aria-label={`Remove ${value.label} as ${label.toLowerCase()}`} onClick={() => onChange(null)}>
            Remove
          </Button>
        </div>
        {hint && !error && <p id={`${inputId}-hint`} className="t-small text-muted">{hint}</p>}
        {error && <p id={`${inputId}-error`} role="alert" className="t-small text-danger">{error}</p>}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="t-small font-[550] text-ink">{label}</label>
      <div className="relative">
        <input
          id={inputId}
          role="combobox"
          aria-expanded={showPopup}
          aria-controls={showPopup && results.length > 0 ? listId : undefined}
          aria-autocomplete="list"
          aria-activedescendant={showPopup && results.length > 0 ? `${listId}-${current}` : undefined}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          autoComplete="off"
          maxLength={80}
          placeholder="Search by name"
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setActive(0);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
          className={cn(
            "h-10 w-full rounded-md border bg-surface px-3 t-body text-ink placeholder:text-subtle hover:border-muted focus-visible:border-accent focus-visible:outline-2 focus-visible:outline-offset-0",
            error ? "border-danger" : "border-line-strong",
          )}
        />
        {showPopup && (
          <div className="enter absolute inset-x-0 top-full z-30 mt-1 max-h-64 overflow-y-auto rounded-md border border-line bg-surface shadow-pop">
            {results.length > 0 ? (
              <ul id={listId} role="listbox" aria-label={`${label} suggestions`}>
                {results.map((p, i) => (
                  <li
                    key={p.id}
                    id={`${listId}-${i}`}
                    role="option"
                    aria-selected={i === current}
                    onMouseDown={(e) => {
                      e.preventDefault(); // keep focus in the input so blur does not close the list first
                      pick(i);
                    }}
                    onMouseEnter={() => setActive(i)}
                    className={cn("cursor-pointer px-3 py-2", i === current && "bg-sunken")}
                  >
                    <span className="block t-body font-[560]">{p.first_name} {p.last_name}</span>
                    <span className="block t-small text-muted">{p.job_title}, {p.department_name}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-3 py-3 t-small text-muted">{waiting ? "Searching…" : `No one matches "${term}". Try a shorter name.`}</p>
            )}
          </div>
        )}
      </div>
      <p role="status" className="sr-only">
        {showPopup && !waiting ? `${results.length} ${results.length === 1 ? "person" : "people"} found` : ""}
      </p>
      {hint && !error && <p id={`${inputId}-hint`} className="t-small text-muted">{hint}</p>}
      {error && <p id={`${inputId}-error`} role="alert" className="t-small text-danger">{error}</p>}
    </div>
  );
}
