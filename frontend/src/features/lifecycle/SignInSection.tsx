import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { ActivationLinkBox } from "@/features/auth/ActivationLinkBox";
import { activationApi, type CaseSignIn, type CaseSignInLink } from "@/features/auth/activationApi";
import { FormMessage, errorText, formatDate, useRefresh } from "./shared";

const NO_SIGN_IN = { tone: "neutral" as Tone, text: "PeopleOS sign-in: none" };
const SIGN_IN_PILL: Record<string, { tone: Tone; text: string }> = {
  none: NO_SIGN_IN,
  invited: { tone: "info", text: "PeopleOS sign-in: invited" },
  active: { tone: "success", text: "PeopleOS sign-in: active" },
  revoked: { tone: "warning", text: "PeopleOS sign-in: revoked" },
};

function explain(s: CaseSignIn): string {
  if (s.status === "none") return "This person cannot sign in to PeopleOS yet. Create the sign-in to get a one-time activation link.";
  if (s.status === "invited")
    return s.link_expired
      ? "The activation link has expired and was not used. Make a new one."
      : `Waiting for the person to set a password. The link works until ${formatDate(s.link_expires_at)}.`;
  if (s.status === "active") return "The person has set a password and can sign in.";
  return "This sign-in is closed. An HR admin can reopen it from the employee file.";
}

/** Onboarding case: the joiner's own PeopleOS sign-in (PDF §2.2.2 access management). */
export function SignInSection({ caseId, signIn, onboarding }: { caseId: number; signIn: CaseSignIn; onboarding: boolean }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [link, setLink] = useState<CaseSignInLink | null>(null);
  const [error, setError] = useState<string | null>(null);
  const issue = useMutation({
    mutationFn: () => activationApi.caseSignIn(caseId),
    onSuccess: (r) => {
      setLink(r);
      setError(null);
      refresh();
      toast({ tone: "success", title: r.account_created ? "Sign-in created" : "New activation link made", body: "Copy the link and hand it to the person." });
    },
    onError: (e) => setError(errorText(e)),
  });
  const pill = SIGN_IN_PILL[signIn.status] ?? NO_SIGN_IN;
  const label = signIn.status === "none" ? "Create sign-in" : "New activation link";
  return (
    <section className="enter flex flex-col gap-3 rounded-md border border-line bg-surface px-5 py-4" aria-labelledby="sign-in">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="sign-in" className="t-heading">PeopleOS sign-in</h2>
        <StatusPill tone={pill.tone}>{pill.text}</StatusPill>
      </div>
      <p className="t-body text-muted measure">{explain(signIn)}</p>
      {onboarding && signIn.status !== "active" && (
        <p className="t-small text-muted measure">
          The sign-in uses the work email and the employee role. PeopleOS has no e-mail delivery, so HR hands the link over.
          E-mail, VPN and the other systems below stay task records.
        </p>
      )}
      {error && <FormMessage>{error}</FormMessage>}
      {link && <ActivationLinkBox path={link.activation_path} expiresAt={link.expires_at} />}
      {signIn.can_issue && (
        <div>
          <Button variant={signIn.status === "none" ? "primary" : "secondary"} loading={issue.isPending} onClick={() => issue.mutate()}>
            <KeyRound aria-hidden className="size-4" />
            {label}
          </Button>
        </div>
      )}
    </section>
  );
}
