/**
 * PeopleOS sign-in activation (FR-LIFE-012, FR-LIFE-013).
 *
 * HR creates a joiner's sign-in (or reopens a closed one) and gets a one-time activation link.
 * There is no e-mail delivery: HR hands the link over. The token sits in the URL fragment
 * (`/activate#token=…`), which the browser never sends to a server.
 */
import { request, type Schemas } from "@/services/api";

export type SignInState = Schemas["SignInStateOut"];
export type ReactivateResult = Schemas["ReactivateOut"];
export type CaseSignIn = Schemas["LifecycleSignInView"];
export type CaseSignInLink = Schemas["LifecycleSignInLink"];

/** Same rule as the server (backend/app/platform/identity/passwords.py). */
export const PASSWORD_MIN = 12;
export const PASSWORD_MAX = 128;

export const activationApi = {
  activate: (token: string, password: string) =>
    request<void>("POST", "/api/v1/auth/activate", { body: { token, password } }),
  caseSignIn: (caseId: number) =>
    request<CaseSignInLink>("POST", `/api/v1/talent/lifecycle/cases/${caseId}/sign-in`),
  state: (employeeId: number) =>
    request<SignInState>("GET", `/api/v1/accounts/by-employee/${employeeId}`),
  reactivate: (employeeId: number) =>
    request<ReactivateResult>("POST", `/api/v1/accounts/by-employee/${employeeId}/reactivate`),
};

/** Full address of the activation page for a path the API returned. */
export function activationUrl(path: string): string {
  return new URL(path, window.location.origin).toString();
}

/** Reads the token from `#token=…` once. */
export function tokenFromHash(hash: string): string | null {
  const params = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
  const token = params.get("token");
  return token && token.length <= 128 ? token : null;
}
