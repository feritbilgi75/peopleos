import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { Here, renderApp } from "@/test/render";
import { DirectoryPage } from "./DirectoryPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const rows = [
  { id: 9, first_name: "Ada", last_name: "Lovelace", job_title: "Software engineer", department_name: "Engineering", location: "Istanbul" },
  { id: 12, first_name: "Grace", last_name: "Hopper", job_title: "Platform lead", department_name: "Engineering", location: "Ankara" },
];
const profile = {
  id: 9, first_name: "Ada", last_name: "Lovelace", job_title: "Software engineer", department_name: "Engineering",
  work_email: "ada@corvane.example", location: "Istanbul", view: "basic", relationship: "other",
};

function open(permissions: string[], at = "/directory") {
  return renderApp(
    <>
      <Route path="/directory" element={<><DirectoryPage /><Here /></>} />
      <Route path="/people/:id" element={<Here />} />
      <Route path="/people/new" element={<Here />} />
    </>,
    {
      at,
      permissions,
      handler: (url) => {
        if (url.pathname === "/api/v1/directory/employees") return { items: rows, total: 2, limit: 25, offset: 0 };
        if (url.pathname === "/api/v1/directory/employees/9") return profile;
        if (url.pathname === "/api/v1/directory/departments") return [];
        return null;
      },
    },
  );
}

describe("people directory", () => {
  it("opens a quick look in the side panel, and the panel links to the full employee file", async () => {
    const user = userEvent.setup();
    open(["directory:read"]);
    await user.click(await screen.findByRole("button", { name: "Ada Lovelace" }));
    const panel = await screen.findByRole("dialog");
    expect(await within(panel).findByText("Basic profile")).toBeInTheDocument();
    const link = within(panel).getByRole("link", { name: /Open file/ });
    expect(link).toHaveAttribute("href", "/people/9");
    await user.click(link);
    expect(screen.getByTestId("here")).toHaveTextContent("/people/9");
  });

  it("reaches the file link from the keyboard alone", async () => {
    const user = userEvent.setup();
    open(["directory:read"], "/directory?employee=9");
    const link = await screen.findByRole("link", { name: /Open file/ });
    for (let i = 0; i < 6 && document.activeElement !== link; i++) await user.tab();
    expect(link).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(screen.getByTestId("here")).toHaveTextContent("/people/9");
  });

  it("offers Hire someone only to people who may hire", async () => {
    open(["directory:read"]);
    await screen.findByRole("button", { name: "Ada Lovelace" });
    expect(screen.queryByRole("link", { name: /Hire someone/ })).toBeNull();
    cleanup();
    open(["directory:read", "employee:write"]);
    expect(await screen.findByRole("link", { name: /Hire someone/ })).toHaveAttribute("href", "/people/new");
  });
});
