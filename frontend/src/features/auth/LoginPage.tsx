import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Navigate, useLocation, useNavigate } from "react-router";
import { AlertCircle } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, ApiError } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { PasswordField, TextField } from "@/components/ui/TextField";
import { ReportingTree } from "./ReportingTree";

const schema = z.object({
  email: z.string().trim().min(1, "Enter your work email.").email("Enter a valid email address, like name@company.com."),
  password: z.string().min(1, "Enter your password."),
});
type Values = z.infer<typeof schema>;

/** Fictional demo accounts (backend/app/seed.py). Shown only in development builds. */
const DEMO = [
  ["ayla.demir@corvane.example", "Employee"],
  ["mert.kaya@corvane.example", "Manager"],
  ["selin.aydin@corvane.example", "HR specialist"],
  ["deniz.arslan@corvane.example", "HR administrator"],
  ["ops.admin@corvane.example", "System administrator"],
  ["audit@corvane.example", "Auditor"],
] as const;
const SHOW_DEMO = import.meta.env.DEV || import.meta.env.VITE_SHOW_DEMO_ACCOUNTS === "true";

function messageFor(e: unknown): string {
  if (!(e instanceof ApiError)) return "Sign-in failed. Try again.";
  if (e.status === 429) return e.message;
  if (e.status === 0) return e.message;
  // 401 covers both wrong credentials and a locked account (indistinguishable by design).
  if (e.status === 401) return "Email or password is incorrect. After five failed attempts, sign-in is paused for 15 minutes.";
  return "Sign-in is unavailable right now. Try again in a moment.";
}

export function LoginPage() {
  const { user, setUser } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const [serverError, setServerError] = useState<string | null>(null);
  const { register, handleSubmit, setValue, setFocus, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { email: "", password: "" },
  });

  if (user) return <Navigate to={from} replace />;

  const onSubmit = handleSubmit(async ({ email, password }) => {
    setServerError(null);
    try {
      const me = await api.login(email, password);
      setUser(me);
      navigate(from, { replace: true });
    } catch (e) {
      setServerError(messageFor(e));
      setValue("password", "");
      setFocus("password");
    }
  });

  return (
    <div className="grid min-h-dvh md:grid-cols-[minmax(360px,44%)_1fr]">
      <section aria-label="About PeopleOS" className="relative hidden flex-col justify-between bg-rail px-10 py-10 md:flex">
        <img src="/brand/peopleos-wordmark-dark.svg" alt="PeopleOS" className="h-8 w-auto self-start" />
        <div className="flex flex-col gap-8">
          <ReportingTree />
          <p className="t-heading max-w-[34ch] font-[520] text-rail-strong [font-stretch:92%]">
            Access follows the reporting line.
          </p>
          <p className="-mt-6 t-body max-w-[42ch] text-rail-ink">
            You see your own record in full, your team's as a manager, and only what your role allows beyond that.
          </p>
        </div>
        <p className="t-small text-rail-ink/70">Corvane Industries is a fictional company. All people and records are synthetic.</p>
      </section>

      <section className="flex items-center justify-center px-5 py-10">
        <div className="w-full max-w-[380px]">
          <img src="/brand/peopleos-wordmark-light.svg" alt="PeopleOS" className="mb-10 h-7 w-auto md:hidden" />
          <h1 className="t-display">Sign in</h1>
          <p className="mt-2 t-body text-muted">Use your Corvane work account.</p>

          <form onSubmit={onSubmit} noValidate className="mt-8 flex flex-col gap-5" aria-describedby={serverError ? "login-error" : undefined}>
            {serverError && (
              <div id="login-error" role="alert" className="flex gap-2.5 rounded-md border border-danger/30 bg-danger-soft px-3 py-2.5 t-small text-danger">
                <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
                <span>{serverError}</span>
              </div>
            )}
            <TextField
              label="Work email"
              type="email"
              autoComplete="username"
              inputMode="email"
              autoFocus
              placeholder="name@corvane.example"
              error={formState.errors.email?.message}
              {...register("email")}
            />
            <PasswordField
              label="Password"
              autoComplete="current-password"
              error={formState.errors.password?.message}
              {...register("password")}
            />
            <Button type="submit" loading={formState.isSubmitting} className="mt-1 h-10">
              {formState.isSubmitting ? "Signing in…" : "Sign in"}
            </Button>
          </form>

          {SHOW_DEMO && (
            <details className="mt-10 rounded-md border border-line bg-surface">
              <summary className="cursor-pointer px-4 py-3 t-small font-[550] text-ink">Demo accounts (fictional)</summary>
              <div className="border-t border-line px-4 pb-3 pt-2">
                <p className="pb-2 t-small text-muted">Pick one to fill the email. The shared demo password is in the README.</p>
                <ul className="flex flex-col">
                  {DEMO.map(([email, role]) => (
                    <li key={email}>
                      <button
                        type="button"
                        onClick={() => {
                          setValue("email", email, { shouldValidate: true });
                          setFocus("password");
                        }}
                        className="flex w-full items-center justify-between gap-3 rounded-sm px-2 py-1.5 text-left t-small hover:bg-sunken"
                      >
                        <span className="truncate text-ink">{email}</span>
                        <span className="shrink-0 text-muted">{role}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            </details>
          )}
        </div>
      </section>
    </div>
  );
}
