import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { SelectField, Segmented } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { learningApi, type CertScope, type CertStatus, type Certification } from "@/services/talent/learning";
import { CertificationStatus, FormMessage, KEY, PersonPicker, errorText, formatDate, levelOptions } from "./shared";

const STATUS_OPTIONS: { value: CertStatus; label: string }[] = [
  { value: "valid", label: "Valid" },
  { value: "expiring", label: "Expiring within 60 days" },
  { value: "expired", label: "Expired" },
  { value: "revoked", label: "Revoked" },
];

function RecordDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [person, setPerson] = useState<number | null>(null);
  const [type, setType] = useState("");
  const [issued, setIssued] = useState("");
  const [expires, setExpires] = useState("");
  const [evidence, setEvidence] = useState("");
  const types = useQuery({ queryKey: [...KEY, "cert-types"], queryFn: learningApi.certTypes, enabled: open });
  const chosen = types.data?.find((t) => t.key === type);
  const record = useMutation({
    mutationFn: () =>
      learningApi.recordCertification({
        employee_id: person as number,
        type_key: type,
        issued_on: issued,
        expires_on: expires || null,
        evidence_ref: evidence.trim() || null,
      }),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Certification recorded", body: `${c.type_name} for ${c.employee_name}. ${c.status_text}.` });
      onOpenChange(false);
      setIssued("");
      setExpires("");
      setEvidence("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    record.mutate();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Record a certification"
      description="Add the certification a person earned. A certification with a granted level raises the skill level while it is valid."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="cert-form" loading={record.isPending} disabled={person === null || !type || !issued}>Record certification</Button>
        </>
      }
    >
      <form id="cert-form" onSubmit={submit} className="flex flex-col gap-4">
        <PersonPicker value={person} onChange={setPerson} />
        <SelectField
          label="Certification"
          value={type}
          onChange={(e) => setType(e.target.value)}
          placeholder={types.isPending ? "Loading…" : "Choose a certification"}
          options={(types.data ?? []).map((t) => ({ value: t.key, label: t.name }))}
          hint={
            chosen
              ? [
                  chosen.validity_months ? `Valid for ${chosen.validity_months} months.` : "Does not expire.",
                  chosen.grants_level && chosen.skill_name ? `Grants level ${chosen.grants_level} in ${chosen.skill_name}.` : null,
                ].filter(Boolean).join(" ")
              : undefined
          }
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Issued on" type="date" value={issued} onChange={(e) => setIssued(e.target.value)} required />
          <TextField label="Expires on" type="date" value={expires} min={issued || undefined} onChange={(e) => setExpires(e.target.value)} hint="Leave empty to use the standard validity." />
        </div>
        <TextField label="Evidence reference (optional)" maxLength={200} value={evidence} onChange={(e) => setEvidence(e.target.value)} hint="A certificate number or document name. No personal data." />
        {record.isError && <FormMessage>{errorText(record.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

function TypeDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [skill, setSkill] = useState("");
  const [level, setLevel] = useState("");
  const [months, setMonths] = useState("");
  const skills = useQuery({ queryKey: [...KEY, "skills"], queryFn: learningApi.skills, enabled: open, staleTime: 5 * 60_000 });
  const create = useMutation({
    mutationFn: () =>
      learningApi.createCertType({
        key,
        name: name.trim(),
        skill_key: skill || null,
        grants_level: level ? Number(level) : null,
        validity_months: months ? Number(months) : null,
      }),
    onSuccess: (t) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Certification type added", body: t.name });
      onOpenChange(false);
      setKey("");
      setName("");
      setSkill("");
      setLevel("");
      setMonths("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add a certification type"
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="type-form" loading={create.isPending} disabled={!key || name.trim().length < 2}>Add type</Button>
        </>
      }
    >
      <form id="type-form" onSubmit={submit} className="flex flex-col gap-4">
        <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required />
        <TextField label="Key" value={key} onChange={(e) => setKey(e.target.value.toLowerCase())} pattern="[a-z0-9][a-z0-9_-]{1,39}" hint="Lower case letters, digits and dashes. It cannot change later." required />
        <SelectField label="Skill it proves (optional)" value={skill} onChange={(e) => setSkill(e.target.value)} placeholder="No skill" options={(skills.data ?? []).map((s) => ({ value: s.key, label: s.name }))} />
        <SelectField label="Level it grants (optional)" value={level} onChange={(e) => setLevel(e.target.value)} placeholder="No level" options={levelOptions} disabled={!skill} />
        <TextField label="Valid for (months, optional)" type="number" min={1} max={120} value={months} onChange={(e) => setMonths(e.target.value)} hint="Leave empty if it never expires." />
        {create.isError && <FormMessage>{errorText(create.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/** /learning/certifications: who holds which certification, and what is about to lapse. */
export function CertificationsPage() {
  const { can } = useAuth();
  const isHr = can("learning:manage");
  const isManager = can("learning:team");
  const qc = useQueryClient();
  const toast = useToast();
  const [scope, setScope] = useState<CertScope>("me");
  const [status, setStatus] = useState<CertStatus | "">("");
  const [recording, setRecording] = useState(false);
  const [adding, setAdding] = useState(false);
  const [revoking, setRevoking] = useState<Certification | null>(null);
  const list = useQuery({
    queryKey: [...KEY, "certifications", scope, status],
    queryFn: () => learningApi.certifications({ scope, status: status || undefined }),
  });
  const revoke = useMutation({
    mutationFn: (id: number) => learningApi.revokeCertification(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Certification revoked" });
      setRevoking(null);
    },
    onError: (e) => toast({ tone: "error", title: "Could not revoke", body: errorText(e) }),
  });
  const columns: Column<Certification>[] = [
    ...(scope === "me" ? [] : [{ key: "person", header: "Person", cell: (c: Certification) => c.employee_name }]),
    {
      key: "cert",
      header: "Certification",
      cell: (c) => (
        <div>
          <p className="font-[550]">{c.type_name}</p>
          {c.skill_name && <p className="t-small text-muted">{c.skill_name}</p>}
        </div>
      ),
    },
    { key: "issued", header: "Issued", hideOnMobile: true, cell: (c) => <span className="tabular">{formatDate(c.issued_on)}</span> },
    { key: "expires", header: "Expires", cell: (c) => <span className="tabular">{c.expires_on ? formatDate(c.expires_on) : "Never"}</span> },
    { key: "status", header: "Status", cell: (c) => <CertificationStatus cert={c} /> },
    ...(isHr
      ? [{
          key: "action",
          header: "",
          className: "text-right",
          cell: (c: Certification) =>
            c.status === "revoked" ? null : (
              <Button size="sm" variant="ghost" aria-label={`Revoke ${c.type_name} for ${c.employee_name}`} onClick={() => setRevoking(c)}>Revoke</Button>
            ),
        }]
      : []),
  ];
  const scopes = [
    { value: "me" as const, label: "Mine" },
    ...(isManager ? [{ value: "team" as const, label: "My team" }] : []),
    ...(isHr ? [{ value: "all" as const, label: "Everyone" }] : []),
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Certifications"
        description="Certifications and when they expire. People are reminded 60, 30 and 0 days before."
        actions={
          isHr && (
            <>
              <Button variant="secondary" onClick={() => setAdding(true)}>Add a type</Button>
              <Button onClick={() => setRecording(true)}><Plus aria-hidden className="size-4" />Record certification</Button>
            </>
          )
        }
      />
      <div className="flex flex-wrap items-end justify-between gap-3">
        {scopes.length > 1 ? <Segmented label="Whose certifications" value={scope} onChange={setScope} options={scopes} /> : <span />}
        <SelectField
          label="Status"
          className="w-64 max-w-full"
          value={status}
          onChange={(e) => setStatus(e.target.value as CertStatus | "")}
          placeholder="All statuses"
          options={STATUS_OPTIONS}
        />
      </div>
      {list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : (
        <div className="enter">
          <DataTable
            caption="Certifications"
            columns={columns}
            rows={list.data}
            rowKey={(c) => c.id}
            loading={list.isPending}
            emptyText={status ? "No certification has this status." : scope === "me" ? "You have no certifications on record." : "No certifications on record."}
          />
        </div>
      )}
      <RecordDialog open={recording} onOpenChange={setRecording} />
      <TypeDialog open={adding} onOpenChange={setAdding} />
      <ConfirmDialog
        open={revoking !== null}
        onOpenChange={(o) => !o && setRevoking(null)}
        title="Revoke this certification?"
        body={revoking ? `${revoking.type_name} for ${revoking.employee_name} will stop counting as valid. This is recorded in the audit log.` : ""}
        confirmLabel="Revoke"
        destructive
        busy={revoke.isPending}
        onConfirm={() => revoking && revoke.mutate(revoking.id)}
      />
    </div>
  );
}
