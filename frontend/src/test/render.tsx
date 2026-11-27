import type { ReactNode } from "react";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Routes, useLocation } from "react-router";
import { AuthProvider } from "@/app/auth";

/** What the stubbed API returns for one request: a JSON body, or a Response for errors. */
export type Handler = (url: URL) => unknown;

export const failure = (status = 500, message = "The server is unhappy.") =>
  new Response(JSON.stringify({ error: { code: "boom", message } }), { status, headers: { "Content-Type": "application/json" } });

/** Shows where the router is, so a test can see that a click or a key press navigated. */
export function Here() {
  const l = useLocation();
  return <p data-testid="here">{l.pathname}</p>;
}

/**
 * Renders routes inside the real providers with fetch stubbed. `/api/v1/me` is answered
 * here; everything else goes to `handler`. Returns the URLs requested, in order.
 */
export function renderApp(
  routes: ReactNode,
  { at = "/", permissions = [], handler }: { at?: string | { pathname: string; state?: unknown }; permissions?: string[]; handler: Handler },
) {
  const requested: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: URL | string) => {
      const url = new URL(String(input), "http://localhost");
      requested.push(url);
      const body = url.pathname === "/api/v1/me"
        ? { id: 1, email: "u@corvane.example", display_name: "Test User", role: "hr_admin", employee_id: 5, permissions }
        : handler(url);
      return Promise.resolve(
        body instanceof Response ? body : new Response(JSON.stringify(body ?? null), { status: 200, headers: { "Content-Type": "application/json" } }),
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
  return { requested };
}
