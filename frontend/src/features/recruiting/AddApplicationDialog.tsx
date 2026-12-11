import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { recruitingApi, type CandidateSource } from "@/services/talent/recruiting";
import { FormMessage, SOURCE_LABEL, errorField, errorText } from "./shared";

const MAX_CV = 20_000;
const newKey = () => globalThis.crypto?.randomUUID?.() ?? `app-${Date.now()}-${Math.random().toString(36).slice(2)}`;

/**
 * HR adds a candidate to a requisition: choose someone already known, or add a new person.
 * The CV is pasted as plain text. No file is uploaded or kept.
 */
export function AddApplicationDialog({
  requisitionId,
  open,
  onOpenChange,
  onAdded,
}: {
  requisitionId: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAdded: (applicationId: number) => void;
}) {
  const qc = useQueryClient();
  const key = useRef(newKey());
  const [mode, setMode] = useState<"existing" | "new">("existing");
  const [search, setSearch] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [source, setSource] = useState<CandidateSource>("job_board");
  const [cv, setCv] = useState("");

  const found = useQuery({
    queryKey: ["recruiting", "candidates", "pick", search],
    queryFn: () => recruitingApi.candidates({ q: search.trim() || undefined, limit: 25, offset: 0 }),
    enabled: open && mode === "existing",
  });

  const add = useMutation({
    mutationFn: async () => {
      let id = Number(candidateId);
      if (mode === "new") id = (await recruitingApi.createCandidate({ display_name: name.trim(), email: email.trim(), source })).id;
      return recruitingApi.createApplication({ candidate_id: id, requisition_id: requisitionId, cv_text: cv }, key.current);
    },
    onSuccess: (a) => {
      void qc.invalidateQueries({ queryKey: ["recruiting"] });
      onAdded(a.id);
    },
  });

  const ready = (mode === "existing" ? candidateId !== "" : name.trim().length >= 2 && email.includes("@")) && cv.length <= MAX_CV;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) add.mutate();
  };
  const field = errorField(add.error);

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add a candidate"
      description="Add a candidate to this role. They start at the Applied stage."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="add-application" loading={add.isPending} disabled={!ready}>Add to pipeline</Button>
        </>
      }
    >
      <form id="add-application" onSubmit={submit} className="flex flex-col gap-4">
        <div role="radiogroup" aria-label="Who to add" className="flex gap-4 t-body">
          <label className="flex items-center gap-2">
            <input type="radio" name="mode" className="accent-[var(--color-accent)]" checked={mode === "existing"} onChange={() => setMode("existing")} />
            Someone already in the system
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" name="mode" className="accent-[var(--color-accent)]" checked={mode === "new"} onChange={() => setMode("new")} />
            A new person
          </label>
        </div>
        {mode === "existing" ? (
          <>
            <TextField label="Find a candidate" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Type a name or e-mail address" autoComplete="off" />
            <SelectField
              label="Candidate"
              value={candidateId}
              onChange={(e) => setCandidateId(e.target.value)}
              placeholder={found.isPending ? "Loading candidates…" : found.data?.items.length === 0 ? "No one matches" : "Choose a candidate"}
              options={(found.data?.items ?? []).map((c) => ({ value: String(c.id), label: `${c.display_name}, ${c.email}` }))}
              error={field === "candidate_id" ? errorText(add.error) : undefined}
            />
          </>
        ) : (
          <>
            <TextField label="Full name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} error={field === "display_name" ? errorText(add.error) : undefined} />
            <TextField label="E-mail address" type="email" value={email} onChange={(e) => setEmail(e.target.value)} hint="Used only to contact the candidate. It is never shown to panelists." />
            <SelectField label="Where did they come from?" value={source} onChange={(e) => setSource(e.target.value as CandidateSource)} options={Object.entries(SOURCE_LABEL).map(([value, label]) => ({ value, label }))} />
          </>
        )}
        <TextAreaField
          label="CV text"
          value={cv}
          onChange={(e) => setCv(e.target.value)}
          rows={8}
          maxLength={MAX_CV}
          hint={`Paste the CV as plain text, or upload a .txt or .pdf file on the application page later. ${cv.length.toLocaleString("en-GB")} of ${MAX_CV.toLocaleString("en-GB")} characters.`}
          error={field === "cv_text" ? errorText(add.error) : undefined}
        />
        {add.isError && !["candidate_id", "display_name", "cv_text"].includes(field ?? "") && <FormMessage>{errorText(add.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}
