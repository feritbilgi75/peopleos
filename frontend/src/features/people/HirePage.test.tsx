import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { Here } from "@/test/render";
import { HirePage } from "./HirePage";
import { apiError, jsonBody, renderPeople, type Call } from "./testHarness";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const departments = [
  { id: 2, name: "Engineering", code: "ENG" },
  { id: 3, name: "People", code: "PPL" },
];
const colleague = { id: 7, first_name: "Mert", last_name: "Kaya", job_title: "Engineering manager", department_id: 2, department_name: "Engineering", location: "Istanbul" };
const created = { id: 42, first_name: "Ada", last_name: "Lovelace", job_title: "Software engineer", department_id: 2, department_name: "Engineering", work_email: "ada.lovelace@corvane.example", location: "Istanbul", manager_id: 7, status: "active", view: "full", relationship: "other" };

function open(onHire: (c: Call) => unknown | Promise<unknown> = () => created) {
  return renderPeople(
    <>
      <Route path="/people/new" element={<HirePage />} />
      <Route path="/people/:id" element={<Here />} />
    </>,
    {
      at: "/people/new",
      permissions: ["employee:write"],
      handler: (c) => {
        if (c.url.pathname === "/api/v1/directory/departments") return departments;
        if (c.url.pathname === "/api/v1/directory/employees") return { items: [colleague], total: 1, limit: 8, offset: 0 };
        if (c.url.pathname === "/api/v1/hr/employees" && c.method === "POST") return onHire(c);
        return null;
      },
    },
  );
}

const type = (label: string, value: string) => userEvent.type(screen.getByLabelText(label), value);
const date = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

/** Everything the form needs, as a permanent full-time hire. */
async function fillForm(email = "ada.lovelace@corvane.example") {
  await screen.findByLabelText("First name");
  await type("First name", "Ada");
  await type("Last name", "Lovelace");
  await type("Work email", email);
  date("Date of birth", "1990-05-04");
  await type("Phone", "+90 532 555 0101");
  await type("Home city", "Izmir");
  await type("Job title", "Software engineer");
  await userEvent.selectOptions(screen.getByLabelText("Department"), "Engineering");
  await type("Location", "Istanbul");
  await userEvent.selectOptions(screen.getByLabelText("Employment type"), "Full time");
  await userEvent.selectOptions(screen.getByLabelText("Contract type"), "Permanent");
  date("Start date", "2026-12-01");
}

describe("hire form (WP-1a)", () => {
  it("does not send anything while required fields are empty, and says what is missing", async () => {
    const { writes } = open();
    await userEvent.click(await screen.findByRole("button", { name: "Hire employee" }));
    expect(await screen.findByText("Enter a first name.")).toBeInTheDocument();
    expect(screen.getByText("Enter a work email.")).toBeInTheDocument();
    expect(screen.getByText("Choose a department.")).toBeInTheDocument();
    expect(screen.getByText("Choose a contract type.")).toBeInTheDocument();
    // The error is tied to its field for screen readers, not just coloured.
    expect(screen.getByLabelText("First name")).toHaveAccessibleDescription("Enter a first name.");
    expect(writes()).toHaveLength(0);
  });

  it("asks for an end date only on contracts that can have one", async () => {
    open();
    await screen.findByLabelText("Contract type");
    expect(screen.queryByLabelText("End date")).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Contract type"), "Fixed term");
    expect(screen.getByLabelText("End date")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Contract type"), "Permanent");
    expect(screen.queryByLabelText("End date")).toBeNull();
  });

  it("refuses a fixed-term contract without an end date", async () => {
    const { writes } = open();
    await fillForm();
    await userEvent.selectOptions(screen.getByLabelText("Contract type"), "Fixed term");
    await userEvent.click(screen.getByRole("button", { name: "Hire employee" }));
    expect(await screen.findByText("A fixed-term contract needs an end date.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("shows a taken work email under the email field", async () => {
    open(() => apiError(409, "email_taken", "That work e-mail is already in use."));
    await fillForm("taken@corvane.example");
    await userEvent.click(screen.getByRole("button", { name: "Hire employee" }));
    const message = await screen.findByText("That work e-mail is already in use.");
    expect(message).toHaveAttribute("role", "alert");
    expect(screen.getByLabelText("Work email")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Work email")).toHaveAccessibleDescription("That work e-mail is already in use.");
  });

  it("puts a server field error such as the manager cycle under that field", async () => {
    open(() => apiError(422, "manager_inactive", "The manager has left the company.", "manager_id"));
    await fillForm();
    await userEvent.click(screen.getByRole("button", { name: "Hire employee" }));
    expect(await screen.findByText("The manager has left the company.")).toBeInTheDocument();
  });

  it("posts the form as an API body, picks a manager with the keyboard, and opens the new file", async () => {
    const { writes } = open();
    await fillForm();
    // A typed end date must not be sent once the contract is permanent.
    await userEvent.selectOptions(screen.getByLabelText("Contract type"), "Fixed term");
    date("End date", "2027-12-01");
    await userEvent.selectOptions(screen.getByLabelText("Contract type"), "Permanent");

    await userEvent.type(screen.getByLabelText("Manager (optional)"), "Me");
    await screen.findByRole("option", { name: /Mert Kaya/ });
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(screen.getByText("Mert Kaya")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Hire employee" }));
    expect(await screen.findByTestId("here")).toHaveTextContent("/people/42");
    const posts = writes();
    expect(posts).toHaveLength(1);
    expect(jsonBody(posts[0]!)).toEqual({
      first_name: "Ada",
      last_name: "Lovelace",
      work_email: "ada.lovelace@corvane.example",
      job_title: "Software engineer",
      department_id: 2,
      manager_id: 7,
      location: "Istanbul",
      employment_type: "full_time",
      birth_date: "1990-05-04",
      phone: "+90 532 555 0101",
      home_city: "Izmir",
      contract_type: "permanent",
      start_date: "2026-12-01",
    });
  });

  it("does not send the same hire twice when the button is clicked twice", async () => {
    let release: (v: unknown) => void = () => {};
    const slow = new Promise((r) => (release = r));
    const { writes } = open(() => slow.then(() => created));
    await fillForm();
    const button = screen.getByRole("button", { name: "Hire employee" });
    await userEvent.dblClick(button);
    expect(writes()).toHaveLength(1);
    release(null);
  });
});
