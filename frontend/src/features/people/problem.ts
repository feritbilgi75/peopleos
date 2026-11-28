import { ApiError } from "@/services/api";

/** A server or client failure shaped for a form: the field it belongs to, if any, and a message. */
export interface FormProblem {
  field?: string;
  message: string;
}

/**
 * Reads an API error for a form. `aliases` renames the server's field to the form's field
 * (the server says `date` for the termination date, `manager_id` where the form has `manager`).
 */
export function toProblem(e: unknown, aliases: Record<string, string> = {}): FormProblem {
  if (!(e instanceof ApiError)) return { message: "Something went wrong. Try again." };
  if (e.code === "email_taken") return { field: "work_email", message: e.message };
  if (e.code === "file_too_large" || e.code === "file_type" || e.code === "file_empty") return { field: "file", message: e.message };
  const field = e.field ? (aliases[e.field] ?? e.field) : undefined;
  return { field, message: e.status === 403 ? "You can't make this change on this record." : e.message };
}
