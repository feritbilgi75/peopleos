import type { ReactNode } from "react";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Routes } from "react-router";
import { AuthProvider } from "@/app/auth";

/** One request the screen made: enough to check the method, the body and the CSRF header. */
export interface Call {
  url: URL;
  method: string;
  headers: Record<string, string>;
  body: BodyInit | null | undefined;
}

export const jsonBody = (c: Call) => JSON.parse(String(c.body)) as Record<string, unknown>;

export const apiError = (status: number, code: string, message: string, field?: string) =>
  new Response(JSON.stringify({ error: { code, message, request_id: "req-1", details: field ? { field } : undefined } }), {
    status,
    headers: { "Content-Type": "application/json" },
  });

/** The signed-in user is employee 5 ("Test User"). A handler answers every other request. */
export const SELF_ID = 5;

/**
 * Like `renderApp` in src/test/render.tsx, but the handler also sees the method, headers and body,
 * so a test can tell a POST from a GET on the same address and check what was sent.
 */
export function renderPeople(
  routes: ReactNode,
  { at, permissions = [], handler }: { at: string; permissions?: string[]; handler: (c: Call) => unknown | Promise<unknown> },
) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: URL | string, init?: RequestInit) => {
      const call: Call = {
        url: new URL(String(input), "http://localhost"),
        method: init?.method ?? "GET",
        headers: (init?.headers ?? {}) as Record<string, string>,
        body: init?.body,
      };
      calls.push(call);
      const body = call.url.pathname === "/api/v1/me"
        ? { id: 1, email: "u@corvane.example", display_name: "Test User", role: "hr_admin", employee_id: SELF_ID, permissions }
        : handler(call);
      // A handler may return a promise, to keep a request pending while a test looks at the screen.
      return Promise.resolve(body).then((b) =>
        b instanceof Response ? b : new Response(JSON.stringify(b ?? null), { status: call.method === "POST" ? 201 : 200, headers: { "Content-Type": "application/json" } }),
      );
    }),
  );
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={[at]}>
          <Routes>{routes}</Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return { calls, writes: () => calls.filter((c) => c.method !== "GET") };
}
