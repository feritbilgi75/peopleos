import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { TextAreaField } from "@/components/ui/Fields";
import { FormMessage, errorText } from "./shared";

/**
 * Asks for a short reason before something that affects a person or a request: rejecting,
 * withdrawing, sending a requisition back. The server needs at least 3 characters.
 */
export function ReasonDialog({
  open,
  onOpenChange,
  title,
  description,
  label = "Reason",
  confirmLabel,
  destructive,
  busy,
  error,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  label?: string;
  confirmLabel: string;
  destructive?: boolean;
  busy: boolean;
  error: unknown;
  onSubmit: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (reason.trim().length >= 3) onSubmit(reason.trim());
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="reason-form" variant={destructive ? "danger" : "primary"} loading={busy} disabled={reason.trim().length < 3}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <form id="reason-form" onSubmit={submit} className="flex flex-col gap-4">
        <TextAreaField label={label} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} rows={3} hint="At least 3 characters. The reason is kept with the record." />
        {error !== null && error !== undefined && <FormMessage>{errorText(error)}</FormMessage>}
      </form>
    </Dialog>
  );
}
