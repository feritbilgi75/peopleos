import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { ArrowLeft, Download } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { ApiError } from "@/services/api";
import { payrollApi, type ReportRow } from "@/services/hr/payroll";
import { DataNotice, errorMessage, formatPeriod, linkClass, money } from "./shared";

const COLUMNS: { key: keyof ReportRow; label: string }[] = [
  { key: "gross", label: "Gross" },
  { key: "ssi_base", label: "SSI base" },
  { key: "employee_ssi", label: "Employee SSI" },
  { key: "employer_ssi", label: "Employer SSI" },
  { key: "employee_unemployment", label: "Employee unemployment" },
  { key: "employer_unemployment", label: "Employer unemployment" },
  { key: "income_tax", label: "Income tax" },
  { key: "stamp_tax", label: "Stamp tax" },
  { key: "net", label: "Net" },
];

const head = "h-10 whitespace-nowrap px-4 t-small font-[560] text-muted";

/** /payroll/runs/:id/report: department totals for an approved run, with a CSV download. */
export function StatutoryReportPage() {
  const id = Number(useParams().id);
  const [downloadError, setDownloadError] = useState<string>();
  const [downloading, setDownloading] = useState(false);
  const q = useQuery({
    queryKey: ["payroll", "report", id],
    queryFn: () => payrollApi.statutoryReport(id),
    enabled: Number.isInteger(id),
    retry: false,
  });

  const download = async () => {
    setDownloading(true);
    setDownloadError(undefined);
    try {
      const blob = await payrollApi.statutoryReportCsv(id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `statutory-report-${q.data?.period ?? id}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setDownloadError(errorMessage(e, "The file was not downloaded."));
    } finally {
      setDownloading(false);
    }
  };

  const back = (
    <Link to={`/payroll/runs/${id}`} className={`inline-flex w-fit items-center gap-1.5 t-small ${linkClass}`}>
      <ArrowLeft aria-hidden className="size-3.5" /> Back to the run
    </Link>
  );

  if (q.isError) {
    const notApproved = q.error instanceof ApiError && q.error.code === "run_not_approved";
    return (
      <div className="flex flex-col gap-6">
        {back}
        {notApproved ? (
          <EmptyState title="The report is available once the run is approved">
            Statutory figures are final only after approval. Approve the run, then come back to this page.
          </EmptyState>
        ) : (
          <ErrorState error={q.error} onRetry={() => q.refetch()} />
        )}
      </div>
    );
  }

  const report = q.data;
  const departments = report?.rows.filter((r) => r.department_id !== null) ?? [];
  const total = report?.rows.find((r) => r.department_id === null);

  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader
        title={report ? `Statutory report, ${formatPeriod(report.period)}` : "Statutory report"}
        description="Social insurance, unemployment insurance and tax by department for the approved run."
        actions={
          <Button variant="secondary" loading={downloading} disabled={!report} onClick={download}>
            <Download aria-hidden className="size-4" /> Download CSV
          </Button>
        }
      />
      {downloadError && <p role="alert" className="enter t-small text-danger measure">{downloadError}</p>}

      {!report ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <div className="enter overflow-x-auto rounded-md border border-line bg-surface">
          <table className="w-full border-collapse text-left">
            <caption className="sr-only">Statutory totals by department</caption>
            <thead>
              <tr className="border-b border-line bg-sunken/60">
                <th scope="col" className={head}>Department</th>
                <th scope="col" className={`${head} text-right`}>Headcount</th>
                {COLUMNS.map((c) => <th key={c.key} scope="col" className={`${head} text-right`}>{c.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {departments.length === 0 && (
                <tr><td colSpan={COLUMNS.length + 2} className="px-4 py-10 t-body text-muted">This run has no department rows.</td></tr>
              )}
              {departments.map((r) => (
                <tr key={r.department_id} className="border-b border-line">
                  <th scope="row" className="h-12 whitespace-nowrap px-4 text-left t-body font-[450]">{r.department_name}</th>
                  <td className="h-12 px-4 text-right t-body tabular">{r.headcount}</td>
                  {COLUMNS.map((c) => <td key={c.key} className="h-12 whitespace-nowrap px-4 text-right t-body tabular">{money(r[c.key] as string)}</td>)}
                </tr>
              ))}
            </tbody>
            {total && (
              <tfoot>
                <tr className="bg-sunken font-[620]">
                  <th scope="row" className="h-12 px-4 text-left t-body font-[620]">Total</th>
                  <td className="h-12 px-4 text-right t-body tabular">{total.headcount}</td>
                  {COLUMNS.map((c) => <td key={c.key} className="h-12 whitespace-nowrap px-4 text-right t-body tabular">{money(total[c.key] as string)}</td>)}
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
      <DataNotice text={report?.data_notice} />
    </div>
  );
}
