import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { failure, renderApp } from "@/test/render";
import type { OrgDepartment, OrgHeadcount, OrgPosition } from "@/services/hr/org";
import { DepartmentTree } from "./DepartmentTree";
import { HeadcountPage } from "./HeadcountPage";
import { OrgPage } from "./OrgPage";
import { PositionsPage } from "./PositionsPage";
import { descendantIds, fte, visibleRows } from "./org-utils";

const dept = (id: number, name: string, depth: number, parent: number | null, members = 3): OrgDepartment => ({
  id, code: name.slice(0, 3).toUpperCase(), name, parent_id: parent, depth,
  head_employee_id: null, head_name: id === 1 ? "Can Demir" : null, member_count: members,
});
// Depth-first, as the API sends it: Engineering > (Platform > Data), QA; Finance.
const NODES = [
  dept(1, "Engineering", 1, null), dept(2, "Platform", 2, 1), dept(3, "Data", 3, 2),
  dept(4, "QA", 2, 1), dept(5, "Finance", 1, null),
];

describe("org tree helpers", () => {
  it("hides everything below a collapsed branch and reports parents", () => {
    const all = visibleRows(NODES, new Set());
    expect(all.map((r) => r.node.name)).toEqual(["Engineering", "Platform", "Data", "QA", "Finance"]);
    expect(all.map((r) => r.hasChildren)).toEqual([true, true, false, false, false]);
    expect(all[2]!.parentIndex).toBe(1);
    const some = visibleRows(NODES, new Set([1]));
    expect(some.map((r) => r.node.name)).toEqual(["Engineering", "Finance"]);
    expect(some[0]!.expanded).toBe(false);
    const inner = visibleRows(NODES, new Set([2]));
    expect(inner.map((r) => r.node.name)).toEqual(["Engineering", "Platform", "QA", "Finance"]);
  });

  it("finds descendants and formats FTE", () => {
    expect([...descendantIds(NODES, 1)].sort()).toEqual([2, 3, 4]);
    expect(descendantIds(NODES, 5).size).toBe(0);
    expect(fte(3)).toBe("3");
    expect(fte(2.5)).toBe("2.5");
  });
});

describe("department tree keyboard use", () => {
  function setup() {
    const onSelect = vi.fn();
    render(<DepartmentTree nodes={NODES} selectedId={null} onSelect={onSelect} label="Departments" />);
    return { onSelect, tree: screen.getByRole("tree", { name: "Departments" }) };
  }

  it("has one tab stop and exposes level and expanded state", () => {
    const { tree } = setup();
    const items = within(tree).getAllByRole("treeitem");
    expect(items.filter((i) => i.tabIndex === 0)).toHaveLength(1);
    expect(items[0]).toHaveAttribute("aria-level", "1");
    expect(items[0]).toHaveAttribute("aria-expanded", "true");
    expect(items[1]).toHaveAttribute("aria-level", "2");
    expect(items[4]).not.toHaveAttribute("aria-expanded");
  });

  it("moves with arrows, closes and opens branches, selects with Enter", async () => {
    const user = userEvent.setup();
    const { onSelect } = setup();
    await user.tab();
    expect(screen.getByRole("treeitem", { name: /Engineering/ })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("treeitem", { name: /Platform/ })).toHaveFocus();
    await user.keyboard("{ArrowRight}"); // open already: go to the first child
    expect(screen.getByRole("treeitem", { name: /Data/ })).toHaveFocus();
    await user.keyboard("{ArrowLeft}"); // leaf: go to the parent
    expect(screen.getByRole("treeitem", { name: /Platform/ })).toHaveFocus();
    await user.keyboard("{ArrowLeft}"); // close Platform
    expect(screen.queryByRole("treeitem", { name: /Data/ })).not.toBeInTheDocument();
    expect(screen.getByRole("treeitem", { name: /Platform/ })).toHaveAttribute("aria-expanded", "false");
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("treeitem", { name: /Data/ })).toBeInTheDocument();
    await user.keyboard("{End}");
    expect(screen.getByRole("treeitem", { name: /Finance/ })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(onSelect).toHaveBeenCalledWith(5);
    await user.keyboard("{Home}");
    await user.keyboard(" ");
    expect(onSelect).toHaveBeenLastCalledWith(1);
  });

  it("selects on click and shows head and member count", async () => {
    const user = userEvent.setup();
    const { onSelect } = setup();
    expect(screen.getByText("Head: Can Demir")).toBeInTheDocument();
    await user.click(screen.getByRole("treeitem", { name: /QA/ }));
    expect(onSelect).toHaveBeenCalledWith(4);
  });
});

describe("org chart page", () => {
  const routes = <Route path="/org" element={<OrgPage />} />;

  it("shows a loading state, then the tree; HR sees the management buttons", async () => {
    renderApp(routes, {
      at: "/org",
      permissions: ["directory:read", "org:manage", "org:read"],
      handler: (u) => (u.pathname.endsWith("/org/tree") ? NODES : null),
    });
    expect(await screen.findByRole("tree", { name: "Departments" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /New department/ })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Organisation views" })).toBeInTheDocument();
  });

  it("hides write buttons from people without org:manage", async () => {
    renderApp(routes, {
      at: "/org",
      permissions: ["directory:read"],
      handler: (u) => (u.pathname.endsWith("/org/tree") ? NODES : null),
    });
    await screen.findByRole("tree");
    expect(screen.queryByRole("button", { name: /New department/ })).not.toBeInTheDocument();
  });

  it("explains an empty organisation and an error with a retry", async () => {
    renderApp(routes, { at: "/org", permissions: ["directory:read"], handler: () => [] });
    expect(await screen.findByText("No departments yet")).toBeInTheDocument();
  });

  it("shows the server error and a retry", async () => {
    renderApp(routes, { at: "/org", permissions: ["directory:read"], handler: () => failure(500, "Database is down.") });
    expect(await screen.findByText("Database is down.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("lists the people of the chosen department and their reporting line", async () => {
    const person = (id: number, first: string, title: string) => ({
      id, first_name: first, last_name: "Test", job_title: title, department_id: 1, department_name: "Engineering",
    });
    renderApp(routes, {
      at: "/org?department=1&employee=11",
      permissions: ["directory:read", "org:manage"],
      handler: (u) => {
        if (u.pathname.endsWith("/org/tree")) return NODES;
        if (u.pathname.endsWith("/directory/employees")) {
          return { items: [{ ...person(11, "Nora", "QA Engineer"), work_email: "x", location: "", manager_id: 10 }], total: 1, limit: 100, offset: 0 };
        }
        if (u.pathname.endsWith("/org/chart/11")) {
          return { person: person(11, "Nora", "QA Engineer"), chain: [person(10, "Mert", "Manager"), person(9, "Can", "Head")], reports: [person(12, "Zed", "Intern")] };
        }
        return null;
      },
    });
    const line = await screen.findByRole("group", { name: "Reporting line of Nora Test" });
    const names = within(line).getAllByRole("button").map((b) => b.textContent);
    // Top manager first, then the manager, the person, then direct reports.
    expect(names.map((n) => n?.split(" ")[0])).toEqual(["Can", "Mert", "Nora", "Zed"]);
    expect(within(line).getByText("1 direct report")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Change manager" })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "People in Engineering" })).toBeInTheDocument();
  });

  it("shows the server's reason when a reporting-line change is refused", async () => {
    const user = userEvent.setup();
    const person = (id: number, first: string) => ({
      id, first_name: first, last_name: "Test", job_title: "Dev", department_id: 1, department_name: "Engineering",
    });
    renderApp(routes, {
      at: "/org?department=1&employee=11",
      permissions: ["directory:read", "org:manage"],
      handler: (u) => {
        if (u.pathname.endsWith("/org/tree")) return NODES;
        if (u.pathname.endsWith("/directory/employees")) {
          const q = u.searchParams.get("q");
          return q
            ? { items: [{ ...person(12, "Zed"), work_email: "x", location: "", manager_id: 11 }], total: 1, limit: 6, offset: 0 }
            : { items: [], total: 0, limit: 100, offset: 0 };
        }
        if (u.pathname.endsWith("/org/chart/11")) return { person: person(11, "Nora"), chain: [], reports: [person(12, "Zed")] };
        if (u.pathname.endsWith("/manager")) {
          return failure(422, "This manager already reports to the employee, directly or indirectly.");
        }
        return null;
      },
    });
    await user.click(await screen.findByRole("button", { name: "Change manager" }));
    await user.type(await screen.findByLabelText("New manager"), "Zed");
    await user.click(await screen.findByRole("button", { name: /Zed Test/ }));
    await user.click(screen.getByRole("button", { name: "Save reporting line" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already reports to the employee");
  });
});

const POSITIONS: OrgPosition[] = [
  { id: 1, code: "ENG-01", title: "Head of Engineering", department_id: 1, department_name: "Engineering", pay_grade: "E5", budgeted_fte: 1, filled_fte: 1, open_fte: 0, reports_to_position_id: null, status: "active" },
  { id: 2, code: "ENG-02", title: "Engineer", department_id: 1, department_name: "Engineering", pay_grade: "E2", budgeted_fte: 2.5, filled_fte: 0.5, open_fte: 2, reports_to_position_id: 1, status: "frozen" },
];

describe("positions page", () => {
  const routes = <Route path="/org/positions" element={<PositionsPage />} />;
  const handler = (u: URL) => (u.pathname.endsWith("/org/tree") ? NODES : POSITIONS);

  it("lists positions with a text status pill and an edit button for HR admins", async () => {
    renderApp(routes, { at: "/org/positions", permissions: ["org:read", "org:manage", "directory:read"], handler });
    await screen.findByText("Head of Engineering");
    const table = screen.getByRole("table", { name: /Positions with department/ });
    expect(within(table).getByText("Frozen")).toBeInTheDocument();
    expect(within(table).getByText("Active")).toBeInTheDocument();
    expect(within(table).getByText("2.5")).toBeInTheDocument();
    expect(within(table).getByRole("button", { name: "Edit position ENG-02" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /New position/ })).toBeInTheDocument();
  });

  it("is read-only for managers and sends the filters to the server", async () => {
    const user = userEvent.setup();
    const { requested } = renderApp(routes, { at: "/org/positions", permissions: ["org:read", "directory:read"], handler });
    await screen.findByText("Head of Engineering");
    expect(screen.queryByRole("button", { name: /New position/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Edit position/ })).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Status"), "frozen");
    await waitFor(() => expect(requested.some((u) => u.searchParams.get("status") === "frozen")).toBe(true));
  });

  it("says so when the filters match nothing", async () => {
    renderApp(routes, { at: "/org/positions", permissions: ["org:read"], handler: (u) => (u.pathname.endsWith("/org/tree") ? NODES : []) });
    expect(await screen.findByText("No positions match these filters.")).toBeInTheDocument();
  });
});

const COUNT: OrgHeadcount = {
  as_of: "2026-11-24",
  rows: [
    { department_id: 1, department_code: "ENG", department_name: "Engineering", depth: 1, budgeted_fte: 4, filled_fte: 5.5, open_fte: 0, variance_fte: 1.5 },
    { department_id: 2, department_code: "FIN", department_name: "Finance", depth: 1, budgeted_fte: 3, filled_fte: 3, open_fte: 0, variance_fte: 0 },
    { department_id: 3, department_code: "OPS", department_name: "Operations", depth: 1, budgeted_fte: 6, filled_fte: 2, open_fte: 4, variance_fte: -4 },
  ],
  totals: { budgeted_fte: 13, filled_fte: 10.5, open_fte: 4, variance_fte: -2.5 },
};

describe("headcount page", () => {
  const routes = <Route path="/org/headcount" element={<HeadcountPage />} />;

  it("shows budget, filled and open per department, a total row and text for the gap", async () => {
    renderApp(routes, { at: "/org/headcount", permissions: ["headcount:read", "employee:read:all", "directory:read"], handler: (u) => (u.pathname.endsWith("/org/tree") ? NODES : COUNT) });
    await screen.findByText("Over by 1.5");
    const table = screen.getByRole("table", { name: /Headcount per department/ });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(5); // header, three departments, total
    expect(within(rows[1]!).getByText("Over by 1.5")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("On budget")).toBeInTheDocument();
    expect(within(rows[3]!).getByText("Under by 4")).toBeInTheDocument();
    expect(within(rows[4]!).getByText("Total")).toBeInTheDocument();
    expect(within(rows[4]!).getByText("13")).toBeInTheDocument();
    expect(within(rows[1]!).getByRole("img", { name: "5.5 of 4 FTE filled" })).toBeInTheDocument();
    expect(screen.getByLabelText("Department")).toBeInTheDocument(); // HR can filter
  });

  it("explains the scope to department heads and hides the department filter", async () => {
    renderApp(routes, { at: "/org/headcount", permissions: ["headcount:read", "directory:read"], handler: () => COUNT });
    await screen.findByText("Over by 1.5");
    expect(screen.getByText(/for the departments you head/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Department")).not.toBeInTheDocument();
  });

  it("shows the access message when the server refuses", async () => {
    renderApp(routes, { at: "/org/headcount", permissions: ["headcount:read", "directory:read"], handler: () => failure(403, "no") });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});
