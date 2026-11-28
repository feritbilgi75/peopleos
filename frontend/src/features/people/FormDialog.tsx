import type { FormEventHandler, ReactNode } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";

/**
 * A dialog around one form. The submit button sits in the footer and points at the form by id.
 * The form scrolls inside the dialog, so a tall form still fits a phone screen.
 */
export function FormDialog({
  formId, title, description, submitLabel, busy, danger, onOpenChange, onSubmit, general, intro, children,
}: {
  formId: string;
  title: string;
  description?: string;
  submitLabel: string;
  busy?: boolean;
  danger?: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: FormEventHandler<HTMLFormElement>;
  general?: string | null;
  intro?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Dialog
      open
      onOpenChange={onOpenChange}
      title={title}
      description={description}
      footer={
        <>
          <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form={formId} variant={danger ? "danger" : "primary"} loading={busy}>{submitLabel}</Button>
        </>
      }
    >
      <form id={formId} onSubmit={onSubmit} noValidate className="-m-1 flex max-h-[calc(88dvh-12rem)] flex-col gap-4 overflow-y-auto p-1">
        {intro}
        {children}
        {general && <p role="alert" className="t-small text-danger">{general}</p>}
      </form>
    </Dialog>
  );
}
