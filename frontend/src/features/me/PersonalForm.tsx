import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { ApiError } from "@/services/api";
import { essApi, type EssPersonalPatch, type EssProfile } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { FormMessage, PHONE_MESSAGE, PHONE_PATTERN, errorText } from "./shared";

const phone = z.string().trim().regex(PHONE_PATTERN, PHONE_MESSAGE);
const schema = z.object({
  phone,
  home_city: z.string().trim().min(1, "Enter your home city.").max(80, "Use 80 characters or fewer."),
  emergency_contact_name: z.string().trim().max(120, "Use 120 characters or fewer."),
  emergency_contact_phone: z.union([z.literal(""), phone]),
});
type Values = z.infer<typeof schema>;
const FIELDS = ["phone", "home_city", "emergency_contact_name", "emergency_contact_phone"] as const;

/** Only the fields that differ from what the server holds. An emptied emergency contact is cleared with null. */
export function changedFields(values: Values, profile: EssProfile): Partial<EssPersonalPatch> {
  const patch: Partial<EssPersonalPatch> = {};
  if (values.phone !== profile.phone) patch.phone = values.phone;
  if (values.home_city !== profile.home_city) patch.home_city = values.home_city;
  if (values.emergency_contact_name !== (profile.emergency_contact_name ?? "")) patch.emergency_contact_name = values.emergency_contact_name || null;
  if (values.emergency_contact_phone !== (profile.emergency_contact_phone ?? "")) patch.emergency_contact_phone = values.emergency_contact_phone || null;
  return patch;
}

export function PersonalForm({ profile }: { profile: EssProfile }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { register, handleSubmit, setError, reset, formState: { errors, isDirty } } = useForm<Values>({
    resolver: zodResolver(schema),
    values: {
      phone: profile.phone,
      home_city: profile.home_city,
      emergency_contact_name: profile.emergency_contact_name ?? "",
      emergency_contact_phone: profile.emergency_contact_phone ?? "",
    },
  });
  const save = useMutation({
    mutationFn: (patch: Partial<EssPersonalPatch>) => essApi.updatePersonal(patch),
    onSuccess: async (saved) => {
      toast({ tone: "success", title: "Details saved", body: "HR and your manager see the new details straight away." });
      reset({
        phone: saved.phone,
        home_city: saved.home_city,
        emergency_contact_name: saved.emergency_contact_name ?? "",
        emergency_contact_phone: saved.emergency_contact_phone ?? "",
      });
      await qc.invalidateQueries({ queryKey: ["ess"] });
    },
    onError: (e) => {
      const field = e instanceof ApiError ? e.field : undefined;
      if (field && (FIELDS as readonly string[]).includes(field)) setError(field as (typeof FIELDS)[number], { message: errorText(e) });
      else setError("root", { message: errorText(e) });
    },
  });
  const submit = handleSubmit((values) => {
    const patch = changedFields(values, profile);
    if (Object.keys(patch).length === 0) {
      toast({ tone: "success", title: "Nothing to save", body: "Your details are already up to date." });
      return;
    }
    save.mutate(patch);
  });
  return (
    <form onSubmit={submit} noValidate className="flex max-w-xl flex-col gap-4" aria-label="Personal details">
      <TextField label="Mobile phone" type="tel" autoComplete="tel" error={errors.phone?.message} {...register("phone")} />
      <TextField label="Home city" autoComplete="address-level2" error={errors.home_city?.message} {...register("home_city")} />
      <TextField
        label="Emergency contact name"
        autoComplete="off"
        hint="Someone we can call if something happens to you at work. Leave empty to remove."
        error={errors.emergency_contact_name?.message}
        {...register("emergency_contact_name")}
      />
      <TextField label="Emergency contact phone" type="tel" autoComplete="off" error={errors.emergency_contact_phone?.message} {...register("emergency_contact_phone")} />
      {errors.root?.message && <FormMessage>{errors.root.message}</FormMessage>}
      <div>
        <Button type="submit" loading={save.isPending} disabled={!isDirty} className="min-h-[44px] max-sm:w-full sm:min-h-9">
          Save details
        </Button>
      </div>
    </form>
  );
}
