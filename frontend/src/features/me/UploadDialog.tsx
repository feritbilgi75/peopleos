import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { ApiError } from "@/services/api";
import { essApi, type EssUpload } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { FormMessage, TOUCH, errorText } from "./shared";

const MAX_BYTES = 2 * 1024 * 1024;
const ACCEPT = ".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg";

/** A quick check in the browser. The server checks the real file content again. */
export function fileProblem(file: File | null): string | null {
  if (!file) return "Choose a file to upload.";
  if (!/\.(pdf|png|jpe?g)$/i.test(file.name)) return "Only PDF, PNG and JPEG files are accepted.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_BYTES) return "That file is larger than 2 MB.";
  return null;
}

const schema = z.object({
  category: z.enum(["certificate", "other"], { message: "Choose a category." }),
  title: z.string().trim().min(1, "Enter a title.").max(160, "Use 160 characters or fewer."),
});
type Values = z.infer<typeof schema>;

const CATEGORIES = [
  { value: "certificate", label: "Certificate" },
  { value: "other", label: "Other document" },
];

export function UploadDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const { register, handleSubmit, getValues, setValue, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { category: "certificate", title: "" },
  });
  const upload = useMutation({
    mutationFn: (input: EssUpload) => essApi.uploadDocument(input),
    onSuccess: async () => {
      toast({ tone: "success", title: "Document added" });
      await qc.invalidateQueries({ queryKey: ["ess"] });
      onClose();
    },
    onError: (e) => {
      const field = e instanceof ApiError ? e.field : undefined;
      const fileCodes = e instanceof ApiError && ["file_type", "file_too_large", "file_empty"].includes(e.code);
      if (fileCodes || field === "file") setFileError(errorText(e));
      else if (field === "category" || field === "title") setError(field, { message: errorText(e) });
      else setError("root", { message: errorText(e) });
    },
  });
  const submit = handleSubmit((v) => {
    const problem = fileProblem(file);
    setFileError(problem);
    if (problem || !file) return;
    upload.mutate({ file, category: v.category, title: v.title });
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && !upload.isPending && onClose()}
      title="Upload a document"
      description="PDF, PNG or JPEG, up to 2 MB."
      footer={
        <>
          <Button type="button" variant="secondary" className="min-h-[44px] sm:min-h-9" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="ess-upload" loading={upload.isPending} className="min-h-[44px] sm:min-h-9">Upload</Button>
        </>
      }
    >
      <form
        id="ess-upload"
        noValidate
        onSubmit={(e) => {
          setFileError(fileProblem(file)); // the file is not a form value, so check it with the rest
          return submit(e);
        }}
        className={`flex flex-col gap-4 ${TOUCH}`}
      >
        <div className="flex flex-col gap-1.5">
          <label htmlFor="ess-file" className="t-small font-[550] text-ink">File</label>
          <input
            id="ess-file"
            type="file"
            accept={ACCEPT}
            aria-invalid={fileError ? true : undefined}
            aria-describedby={fileError ? "ess-file-error" : undefined}
            onChange={(e) => {
              const picked = e.target.files?.[0] ?? null;
              setFile(picked);
              setFileError(null);
              if (picked && !getValues("title")) setValue("title", picked.name.replace(/\.[^.]+$/, ""));
            }}
            className="w-full rounded-md border border-line-strong bg-surface p-2 t-small file:mr-3 file:rounded-sm file:border-0 file:bg-sunken file:px-3 file:py-1.5 file:t-small file:font-[550] file:text-ink"
          />
          {fileError && <p id="ess-file-error" role="alert" className="t-small text-danger">{fileError}</p>}
        </div>
        <SelectField label="Kind of document" options={CATEGORIES} hint="HR adds contracts, ID copies and payslips." error={errors.category?.message} {...register("category")} />
        <TextField label="Title" autoComplete="off" error={errors.title?.message} {...register("title")} />
        {errors.root?.message && <FormMessage>{errors.root.message}</FormMessage>}
      </form>
    </Dialog>
  );
}
