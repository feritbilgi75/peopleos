import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { AuthProvider } from "@/app/auth";
import { LoginPage } from "./LoginPage";

function json(status: number, body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

const ME = {
  id: 1, email: "ayla.demir@corvane.example", display_name: "Ayla Demir", role: "employee",
  employee_id: 11, permissions: ["directory:read"],
};

function renderLogin(fetchImpl: typeof fetch) {
  vi.stubGlobal("fetch", vi.fn(fetchImpl));
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/" element={<p>Home page</p>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return vi.mocked(fetch);
}

describe("LoginPage (FR-PLAT-001)", () => {
  beforeEach(() => vi.unstubAllGlobals());

  it("validates input before calling the API", async () => {
    const f = renderLogin((input) => (String(input).endsWith("/me") ? json(401, { error: { code: "not_authenticated", message: "" } }) : json(500, {})));
    await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your work email.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Work email"), "not-an-email");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/valid email address/)).toBeInTheDocument();
    expect(f.mock.calls.some(([u]) => String(u).includes("/auth/login"))).toBe(false);
  });

  it("shows a specific message and clears the password on 401", async () => {
    renderLogin((input) =>
      String(input).endsWith("/me")
        ? json(401, { error: { code: "not_authenticated", message: "" } })
        : json(401, { error: { code: "invalid_credentials", message: "Email or password is incorrect." } }),
    );
    await userEvent.type(await screen.findByLabelText("Work email"), "ayla.demir@corvane.example");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is incorrect");
    expect(screen.getByLabelText("Password")).toHaveValue("");
  });

  it("explains the lockout policy without revealing whether the account exists", async () => {
    renderLogin((input) =>
      String(input).endsWith("/me")
        ? json(401, { error: { code: "not_authenticated", message: "" } })
        : json(401, { error: { code: "invalid_credentials", message: "Email or password is incorrect." } }),
    );
    await userEvent.type(await screen.findByLabelText("Work email"), "ayla.demir@corvane.example");
    await userEvent.type(screen.getByLabelText("Password"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/five failed attempts.*15 minutes/);
  });

  it("signs in and navigates home", async () => {
    const f = renderLogin((input) => (String(input).endsWith("/me") ? json(401, { error: { code: "x", message: "" } }) : json(200, ME)));
    await userEvent.type(await screen.findByLabelText("Work email"), "ayla.demir@corvane.example");
    await userEvent.type(screen.getByLabelText("Password"), "PeopleOS-demo-2026");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Home page")).toBeInTheDocument();
    const [, init] = f.mock.calls.find(([u]) => String(u).includes("/auth/login"))!;
    expect(JSON.parse(String(init?.body))).toEqual({ email: "ayla.demir@corvane.example", password: "PeopleOS-demo-2026" });
    expect(init?.credentials).toBe("same-origin");
  });

  it("toggles password visibility", async () => {
    renderLogin(() => json(401, { error: { code: "x", message: "" } }));
    const pw = await screen.findByLabelText("Password");
    expect(pw).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(pw).toHaveAttribute("type", "text");
    await waitFor(() => expect(screen.getByRole("button", { name: "Hide password" })).toHaveAttribute("aria-pressed", "true"));
  });
});
