import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { PageHeader } from "@/components/ui/Page";
import { useToast } from "@/components/ui/Toast";
import { RequisitionForm } from "./RequisitionForm";

/** /recruiting/requisitions/new: raise a requisition as a draft, or send it to HR at once. */
export function NewRequisitionPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="New requisition"
        description="Describe the role and the skills to look for. HR approves it before candidates can apply. You cannot approve your own."
      />
      <div className="enter">
        <RequisitionForm
          onCancel={() => navigate("/recruiting")}
          onSaved={(r, submitted) => {
            void qc.invalidateQueries({ queryKey: ["recruiting"] });
            toast({
              tone: "success",
              title: submitted ? "Sent to HR for approval" : "Draft saved",
              body: r.title,
            });
            navigate(`/recruiting/requisitions/${r.id}`);
          }}
        />
      </div>
    </div>
  );
}
