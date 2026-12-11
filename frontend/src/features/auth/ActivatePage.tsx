import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link } from "react-router";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { ApiError } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { PasswordField } from "@/components/ui/TextField";
import { ReportingTree } from "./ReportingTree";
import { PASSWORD_MAX, PASSWORD_MIN, activationApi, tokenFromHash } from "./activationApi";

const schema = z
  .object({
    password: z
      .string()
      .min(PASSWORD_MIN, `Use at least ${PASSWORD_MIN} characters.`)
      .max(PASSWORD_MAX, `Use at most ${PASSWORD_MAX} characters.`),
    repeat: z.string().min(1, "Type the password again."),
  })
  .refine((v) => v.password === v.repeat, { path: ["repeat"], message: "The two passwords are not the same." });
type Values = z.infer<typeof schema>;

const INVALID = "This activation link is not valid any more. It may be used, replaced or older than 72 hours. Ask HR for a new one.";

/**
 * Read the token once and take it out of the address bar, so it does not stay in the
 * browser history or show on screen. It is kept in memory only.
 */
function useTokenOnce(): string | null {
  const [token] = useState(() => {
    const t = tokenFromHash(window.location.hash);
    if (window.location.hash) window.history.replaceState(window.history.state, "", window.location.pathname);
    return t;
  });
  return token;
}

/** /activate#token=…: a new or reopened sign-in sets its own password (no session needed). */
export function ActivatePage() {
  const token = useTokenOnce();
  const [linkError, setLinkError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const { register, handleSubmit, setError, setFocus, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { password: "", repeat: "" },
  });

  const onSubmit = handleSubmit(async ({ password }) => {
    if (!token) return;
    setLinkError(null);
    try {
      await activationApi.activate(token, password);
      setDone(true);
    } catch (e) {
      if (e instanceof ApiError && e.status === 422 && e.code === "weak_password") {
        setError("password", { message: e.message });
        setFocus("password");
      } else if (e instanceof ApiError && (e.status === 429 || e.status === 0)) {
        setLinkError(e.message);
      } else if (e instanceof ApiError && e.status === 400) {
        setLinkError(INVALID);
      } else {
        setLinkError("PeopleOS could not save the password. Try again in a moment.");
      }
    }
  });

  return (
    <div className="grid min-h-dvh md:grid-cols-[minmax(360px,44%)_1fr]">
      <section aria-label="About PeopleOS" className="relative hidden flex-col justify-between bg-rail px-10 py-10 md:flex">
        <img src="/brand/peopleos-wordmark-dark.svg" alt="PeopleOS" className="h-8 w-auto self-start" />
        <div className="flex flex-col gap-8">
          <ReportingTree />
          <p className="t-heading max-w-[34ch] font-[520] text-rail-strong [font-stretch:92%]">
            Your sign-in, your password.
          </p>
          <p className="-mt-6 t-body max-w-[42ch] text-rail-ink">
            HR opened a PeopleOS sign-in for you. Nobody else knows the password you choose here.
          </p>
        </div>
        <p className="t-small text-rail-ink/70">Corvane Industries is a fictional company. All people and records are synthetic.</p>
      </section>

      <main className="flex items-center justify-center px-5 py-10">
        <div className="w-full max-w-[380px]">
          <img src="/brand/peopleos-wordmark-light.svg" alt="PeopleOS" className="mb-10 h-7 w-auto md:hidden" />
          {done ? (
            <div className="enter flex flex-col gap-4" role="status">
              <CheckCircle2 aria-hidden className="size-6 text-success" />
              <h1 className="t-display">Password set</h1>
              <p className="t-body text-muted">Your sign-in is open. Sign in with your work email and the new password.</p>
              <Link to="/login" className="t-body font-[550] text-accent underline-offset-2 hover:underline">
                Go to sign in
              </Link>
            </div>
          ) : !token ? (
            <div className="enter flex flex-col gap-4">
              <h1 className="t-display">Set your password</h1>
              <p role="alert" className="t-body text-muted">
                This page needs the activation link HR gave you. Open the full link, or ask HR for a new one.
              </p>
              <Link to="/login" className="t-body font-[550] text-accent underline-offset-2 hover:underline">
                Go to sign in
              </Link>
            </div>
          ) : (
            <>
              <h1 className="t-display">Set your password</h1>
              <p className="mt-2 t-body text-muted">The link works once. After this you sign in with your work email.</p>
              <form onSubmit={onSubmit} noValidate className="mt-8 flex flex-col gap-5" aria-describedby={linkError ? "activate-error" : undefined}>
                {linkError && (
                  <div id="activate-error" role="alert" className="enter flex gap-2.5 rounded-md border border-danger/30 bg-danger-soft px-3 py-2.5 t-small text-danger">
                    <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
                    <span>{linkError}</span>
                  </div>
                )}
                <PasswordField
                  label="New password"
                  autoComplete="new-password"
                  autoFocus
                  hint={`At least ${PASSWORD_MIN} characters, not your email name. A few unrelated words work well.`}
                  error={formState.errors.password?.message}
                  {...register("password")}
                />
                <PasswordField
                  label="Repeat password"
                  autoComplete="new-password"
                  error={formState.errors.repeat?.message}
                  {...register("repeat")}
                />
                <Button type="submit" loading={formState.isSubmitting} className="mt-1 h-10">
                  {formState.isSubmitting ? "Saving…" : "Set password"}
                </Button>
              </form>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
