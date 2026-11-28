import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus } from "lucide-react";
import { hrisApi, type Qualification, type QualificationInput } from "@/services/hr/hris";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { FormDialog } from "../FormDialog";
import { QUALIFICATION_KIND, day, label, options, today } from "../format";
import { useEmployeeMutation, useServerProblem } from "../useEmployeeMutation";
import type { TabContext } from "./types";

const schema = z
  .object({
    kind: z.string().refine((v) => v in QUALIFICATION_KIND, "Choose a kind."),
    title: z.string().trim().min(2, "Enter a title of at least 2 characters.").max(160, "Use 160 characters or fewer."),
    issuer: z.string().trim().min(2, "Enter who issued it, at least 2 characters.").max(160, "Use 160 characters or fewer."),
    awarded_on: z.string().min(1, "Enter the award date.").refine((v) => v <= today(), "The award date can't be in the future."),
    expires_on: z.string(),
  })
  .superRefine((v, ctx) => {
    if (v.expires_on && v.awarded_on && v.expires_on < v.awarded_on) {
      ctx.addIssue({ code: "custom", path: ["expires_on"], message: "The expiry date is before the award date." });
    }
  });
type Values = z.infer<typeof schema>;
const FIELDS = Object.keys(schema.shape);

function AddQualificationDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { kind: "", title: "", issuer: "", awarded_on: "", expires_on: "" },
  });
  const problems = useServerProblem<Values>(setError, FIELDS);
  const save = useEmployeeMutation(id, (body: QualificationInput) => hrisApi.addQualification(id, body), {
    success: "Qualification added",
    onDone: onClose,
    onProblem: problems.apply,
  });
  const submit = handleSubmit((v) => {
    problems.clear();
    save.mutate({
      kind: v.kind as QualificationInput["kind"],
      title: v.title,
      issuer: v.issuer,
      awarded_on: v.awarded_on,
      expires_on: v.expires_on || undefined,
    });
  });
  return (
    <FormDialog formId="add-qualification" title="Add qualification" submitLabel="Add qualification" busy={save.isPending} onOpenChange={(o) => !o && onClose()} onSubmit={submit} general={problems.general}>
      <SelectField label="Kind" placeholder="Choose a kind" options={options(QUALIFICATION_KIND)} error={errors.kind?.message} {...register("kind")} />
      <TextField label="Title" autoComplete="off" error={errors.title?.message} {...register("title")} />
      <TextField label="Issued by" autoComplete="off" error={errors.issuer?.message} {...register("issuer")} />
      <TextField label="Awarded on" type="date" max={today()} error={errors.awarded_on?.message} {...register("awarded_on")} />
      <TextField label="Expires on (optional)" type="date" error={errors.expires_on?.message} {...register("expires_on")} />
    </FormDialog>
  );
}

export function QualificationsTab({ id, canEdit }: TabContext) {
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Qualification | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["hris", id, "qualifications"], queryFn: () => hrisApi.qualifications(id), retry: false });
  const remove = useEmployeeMutation(id, (qid: number) => hrisApi.removeQualification(id, qid), {
    success: "Qualification removed",
    onDone: () => setRemoving(null),
    onProblem: (p) => setRemoveError(p.message),
  });

  const columns: Column<Qualification>[] = [
    { key: "kind", header: "Kind", cell: (r) => label(QUALIFICATION_KIND, r.kind), hideOnMobile: true },
    {
      key: "title",
      header: "Title",
      cell: (r) => (
        <div className="min-w-0">
          <span className="font-[560]">{r.title}</span>
          <p className="t-small text-muted md:hidden">{label(QUALIFICATION_KIND, r.kind)}, {r.issuer}</p>
        </div>
      ),
    },
    { key: "issuer", header: "Issuer", cell: (r) => <span className="text-muted">{r.issuer}</span>, hideOnMobile: true },
    { key: "awarded", header: "Awarded", cell: (r) => <span className="tabular">{day(r.awarded_on)}</span>, hideOnMobile: true },
    {
      key: "expires",
      header: "Expires",
      cell: (r) =>
        r.expires_on ? (
          <span className="flex flex-wrap items-center gap-2">
            <span className="tabular">{day(r.expires_on)}</span>
            {r.expires_on < today() && <StatusPill tone="warning">Expired</StatusPill>}
          </span>
        ) : (
          <span className="text-muted">No expiry</span>
        ),
    },
    ...(canEdit
      ? [{
          key: "actions",
          header: "Actions",
          className: "text-right",
          cell: (r: Qualification) => (
            <Button variant="ghost" size="sm" aria-label={`Remove ${r.title}`} onClick={() => { setRemoveError(null); setRemoving(r); }}>
              Remove
            </Button>
          ),
        } satisfies Column<Qualification>]
      : []),
  ];

  return (
    <section aria-label="Qualifications">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3">
        <h2 className="t-heading">Qualifications</h2>
        {canEdit && (
          <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>
            <Plus aria-hidden className="size-3.5" /> Add qualification
          </Button>
        )}
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : q.data?.length === 0 ? (
        <EmptyState title="No qualifications on file">{canEdit ? "Use Add qualification for degrees, certificates, languages and licences." : "HR records degrees, certificates, languages and licences here."}</EmptyState>
      ) : (
        <DataTable caption="Qualifications" columns={columns} rows={q.data} rowKey={(r) => r.id} loading={q.isPending} />
      )}
      {adding && <AddQualificationDialog id={id} onClose={() => setAdding(false)} />}
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title="Remove this qualification?"
        body={
          <>
            <p>{removing ? `"${removing.title}" will be removed from this file.` : ""}</p>
            {removeError && <p role="alert" className="mt-2 text-danger">{removeError}</p>}
          </>
        }
        confirmLabel="Remove"
        destructive
        busy={remove.isPending}
        onConfirm={() => removing && remove.mutate(removing.id)}
      />
    </section>
  );
}
