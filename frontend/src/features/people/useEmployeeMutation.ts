import { useState } from "react";
import type { FieldValues, Path, UseFormSetError } from "react-hook-form";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/ui/Toast";
import { toProblem, type FormProblem } from "./problem";

/**
 * A write on one employee's file. On success every query of that file is refreshed (so each tab
 * shows the new state), the directory list is refreshed, and a toast says what happened.
 */
export function useEmployeeMutation<V, R = unknown>(
  employeeId: number,
  run: (v: V) => Promise<R>,
  { success, onDone, onProblem, aliases }: {
    success: string;
    onDone?: (r: R) => void;
    onProblem: (p: FormProblem) => void;
    aliases?: Record<string, string>;
  },
) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: run,
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["hris", employeeId] });
      qc.invalidateQueries({ queryKey: ["employee", employeeId] });
      qc.invalidateQueries({ queryKey: ["employees"] });
      toast({ tone: "success", title: success });
      onDone?.(r);
    },
    onError: (e) => onProblem(toProblem(e, aliases)),
  });
}

/** Puts a server problem under its field when the form has that field, else in one general line. */
export function useServerProblem<T extends FieldValues>(setError: UseFormSetError<T>, known: readonly string[]) {
  const [general, setGeneral] = useState<string | null>(null);
  const apply = (p: FormProblem) => {
    if (p.field && known.includes(p.field)) setError(p.field as Path<T>, { type: "server", message: p.message });
    else setGeneral(p.message);
  };
  return { general, clear: () => setGeneral(null), apply };
}
