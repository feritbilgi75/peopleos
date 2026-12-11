import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { ApiError } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { ActivationLinkBox } from "@/features/auth/ActivationLinkBox";
import { activationApi, type ReactivateResult } from "@/features/auth/activationApi";

const PILL: Record<string, { tone: Tone; text: string }> = {
  none: { tone: "neutral", text: "PeopleOS sign-in: none" },
  invited: { tone: "info", text: "PeopleOS sign-in: invited" },
  active: { tone: "success", text: "PeopleOS sign-in: active" },
  revoked: { tone: "warning", text: "PeopleOS sign-in: revoked" },
};

/**
 * Employee file, HR admin only (employee:terminate): the person's PeopleOS sign-in and, when it
 * is closed, "Reopen sign-in". Reopening never restores the old password or sessions: it makes
 * a one-time activation link and the person sets a new password.
 */
export function SignInPanel({ employeeId, employed }: { employeeId: number; employed: boolean }) {
  const toast = useToast();
  const qc = useQueryClient();
  const key = ["identity", "sign-in", employeeId];
  const state = useQuery({ queryKey: key, queryFn: () => activationApi.state(employeeId), retry: false });
  const [link, setLink] = useState<ReactivateResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reopen = useMutation({
    mutationFn: () => activationApi.reactivate(employeeId),
    onSuccess: (r) => {
      setLink(r);
      setError(null);
      void qc.invalidateQueries({ queryKey: key });
      if (r.changed) toast({ tone: "success", title: "Activation link made", body: "Copy the link and hand it to the person." });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Something went wrong. Try again."),
  });
  const s = state.data;
  const pill = s ? PILL[s.status] : undefined;
  if (!s || !pill) return null;
  const closed = s.status === "revoked" || s.status === "invited";
  const text =
    s.status === "none"
      ? "No PeopleOS sign-in. A joiner's sign-in is created from the onboarding case."
      : s.status === "active"
        ? "The person can sign in."
        : s.status === "invited"
          ? s.link_expired
            ? "Waiting for a password, but the activation link has expired."
            : "Waiting for the person to set a password with the activation link."
          : "The sign-in is closed. Reopening makes a new activation link; the old password and sessions do not come back.";
  return (
    <section className="enter flex flex-col gap-3 rounded-md border border-line bg-surface px-5 py-4" aria-labelledby="sign-in-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="sign-in-panel" className="t-heading">PeopleOS sign-in</h2>
        <StatusPill tone={pill.tone}>{pill.text}</StatusPill>
      </div>
      <p className="t-body text-muted measure">{text}</p>
      {error && <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">{error}</p>}
      {link?.activation_path && link.expires_at && <ActivationLinkBox path={link.activation_path} expiresAt={link.expires_at} />}
      {closed && employed && (
        <div>
          <Button variant="secondary" loading={reopen.isPending} onClick={() => reopen.mutate()}>
            <KeyRound aria-hidden className="size-4" />
            {s.status === "revoked" ? "Reopen sign-in" : "New activation link"}
          </Button>
        </div>
      )}
    </section>
  );
}
