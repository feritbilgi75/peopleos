import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { AuthProvider } from "@/app/auth";
import { ActivatePage } from "./ActivatePage";
import { tokenFromHash } from "./activationApi";

const TOKEN = "tok_" + "a".repeat(39);

function json(status: number, body: unknown) {
  return Promise.resolve(new Response(body === null ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

function renderActivate(answer: (body: { token: string; password: string }) => Promise<Response>, hash = `#token=${TOKEN}`) {
  window.history.replaceState(null, "", `/activate${hash}`);
  const fetchMock = vi.fn((input: URL | string, init?: RequestInit) => {
    if (String(input).endsWith("/me")) return json(401, { error: { code: "not_authenticated", message: "" } });
    return answer(JSON.parse(String(init?.body)) as { token: string; password: string });
  });
  vi.stubGlobal("fetch", fetchMock);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/activate"]}>
          <Routes>
            <Route path="/activate" element={<ActivatePage />} />
            <Route path="/login" element={<p>Sign-in page</p>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return fetchMock;
}

async function fill(password: string, repeat = password) {
  await userEvent.type(screen.getByLabelText("New password"), password);
  await userEvent.type(screen.getByLabelText("Repeat password"), repeat);
  await userEvent.click(screen.getByRole("button", { name: "Set password" }));
}

describe("ActivatePage (FR-LIFE-012)", () => {
  beforeEach(() => vi.unstubAllGlobals());

  it("reads the token from the fragment and takes it out of the address bar", () => {
    renderActivate(() => json(204, null));
    expect(window.location.hash).toBe("");
    expect(screen.getByLabelText("New password")).toHaveFocus();
  });

  it("sends the token and the password, then points to sign in", async () => {
    const f = renderActivate(() => json(204, null));
    await fill("Lantern-Orbit-7319");
    expect(await screen.findByRole("heading", { name: "Password set" })).toBeInTheDocument();
    const post = f.mock.calls.find(([u]) => String(u).endsWith("/api/v1/auth/activate"));
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ token: TOKEN, password: "Lantern-Orbit-7319" });
    expect(screen.getByRole("link", { name: "Go to sign in" })).toHaveAttribute("href", "/login");
  });

  it("checks length and the repeat before calling the API", async () => {
    const f = renderActivate(() => json(204, null));
    await fill("short", "short");
    expect(await screen.findByText("Use at least 12 characters.")).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("New password"));
    await userEvent.clear(screen.getByLabelText("Repeat password"));
    await fill("Lantern-Orbit-7319", "Lantern-Orbit-7320");
    expect(await screen.findByText("The two passwords are not the same.")).toBeInTheDocument();
    expect(f.mock.calls.filter(([u]) => String(u).endsWith("/activate"))).toHaveLength(0);
  });

  it("shows one message for any bad link", async () => {
    renderActivate(() => json(400, { error: { code: "activation_invalid", message: "This activation link is not valid. Ask HR for a new one." } }));
    await fill("Lantern-Orbit-7319");
    expect(await screen.findByRole("alert")).toHaveTextContent(/not valid any more.*Ask HR for a new one/);
  });

  it("puts a server password rule message on the password field", async () => {
    renderActivate(() => json(422, { error: { code: "weak_password", message: "Do not use your e-mail address in the password.", details: { field: "password" } } }));
    await fill("ayla.demir-2026-Zq");
    await waitFor(() => expect(screen.getByText("Do not use your e-mail address in the password.")).toBeInTheDocument());
    expect(screen.getByLabelText("New password")).toHaveFocus();
  });

  it("without a token there is no form", () => {
    renderActivate(() => json(204, null), "");
    expect(screen.queryByLabelText("New password")).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("needs the activation link");
  });

  it("parses only a token of sensible length", () => {
    expect(tokenFromHash("#token=abc")).toBe("abc");
    expect(tokenFromHash("#other=1")).toBeNull();
    expect(tokenFromHash(`#token=${"x".repeat(129)}`)).toBeNull();
  });
});
