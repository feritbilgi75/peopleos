import type { ReactNode } from "react";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Routes } from "react-router";
import { AuthProvider } from "@/app/auth";
import { ToastProvider } from "@/components/ui/Toast";

/** One request the screen made: enough to check the method, the body and the address. */
export interface Call {
  url: URL;
  method: string;
  body: BodyInit | null | undefined;
}

export const jsonBody = (c: Call) => JSON.parse(String(c.body)) as Record<string, unknown>;

export const apiError = (status: number, code: string, message: string, field?: string) =>
  new Response(JSON.stringify({ error: { code, message, request_id: "req-1", details: field ? { field } : undefined } }), {
    status,
    headers: { "Content-Type": "application/json" },
  });

/**
 * Renders routes inside the real providers with fetch stubbed. `/api/v1/me` is answered here; a
 * handler answers everything else. It may return a promise to keep a request pending.
 */
export function renderMe(
  routes: ReactNode,
  { at = "/", permissions = ["directory:read", "ess:use"], handler }: { at?: string; permissions?: string[]; handler: (c: Call) => unknown },
) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: URL | string, init?: RequestInit) => {
      const call: Call = { url: new URL(String(input), "http://localhost"), method: init?.method ?? "GET", body: init?.body };
      calls.push(call);
      const body =
        call.url.pathname === "/api/v1/me"
          ? { id: 1, email: "ayla@corvane.example", display_name: "Ayla Demir", role: "employee", employee_id: 11, permissions }
          : handler(call);
      return Promise.resolve(body).then((b) =>
        b instanceof Response ? b : new Response(JSON.stringify(b ?? null), { status: call.method === "POST" ? 201 : 200, headers: { "Content-Type": "application/json" } }),
      );
    }),
  );
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[at]}>
            <Routes>{routes}</Routes>
          </MemoryRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return { calls, writes: () => calls.filter((c) => c.method !== "GET") };
}
