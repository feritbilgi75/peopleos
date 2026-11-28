import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { useToast } from "@/components/ui/Toast";
import { learningApi } from "@/services/talent/learning";
import { FormMessage, KEY, errorText, levelOptions } from "./shared";

/**
 * The skill assessment form. `self` is your own view and never changes the level others
 * read. `manager` sets the level that decision support and analytics read (server decides who may).
 */
export function AssessDialog({
  open,
  onOpenChange,
  source,
  employeeId,
  personName,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  source: "self" | "manager";
  employeeId?: number;
  personName?: string;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [skill, setSkill] = useState("");
  const [level, setLevel] = useState("3");
  const [note, setNote] = useState("");
  const skills = useQuery({ queryKey: [...KEY, "skills"], queryFn: learningApi.skills, staleTime: 5 * 60_000 });
  const save = useMutation({
    mutationFn: () =>
      learningApi.assess({ employee_id: employeeId, skill_key: skill, level: Number(level), source, note: note.trim() || null }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast(
        source === "self"
          ? { tone: "success", title: "Your rating is saved", body: "Your manager decides the level others see. Both levels show on your skills." }
          : { tone: "success", title: "Level saved", body: r.changed ? `The current level is now ${r.current_level} of 5.` : "The current level stays the same." },
      );
      onOpenChange(false);
      setSkill("");
      setNote("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const grouped = (skills.data ?? []).map((s) => ({ value: s.key, label: `${s.name} (${s.category})` }));
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={source === "self" ? "Rate your own skill" : `Assess a skill${personName ? ` for ${personName}` : ""}`}
      description={
        source === "self"
          ? "Your rating is stored next to the current level. It does not change the level others read."
          : "This sets the current level. Decision support and analytics read it straight away."
      }
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="assess-form" loading={save.isPending} disabled={!skill}>
            {source === "self" ? "Save my rating" : "Save level"}
          </Button>
        </>
      }
    >
      <form id="assess-form" onSubmit={submit} className="flex flex-col gap-4">
        <SelectField
          label="Skill"
          value={skill}
          onChange={(e) => setSkill(e.target.value)}
          placeholder={skills.isPending ? "Loading skills…" : "Choose a skill"}
          options={grouped}
          required
        />
        <SelectField label="Level" value={level} onChange={(e) => setLevel(e.target.value)} options={levelOptions} />
        <TextAreaField label="Note (optional)" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} hint="Keep it to the work itself." />
        {save.isError && <FormMessage>{errorText(save.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}
