"""PeopleOS backend load test for Modules 1-3 (core_hr, talent, analytics).

Companion to locustfile.py (platform sign-in and Module 4); same method: Locust headless, one
class per module, selected by class name and tag via run_benchmarks_m123.sh.

- Module1User: employee directory, "my HR" (ESS), weekly timesheet, team, payroll run detail.
- Module2User: requisitions, candidates, course catalogue, goal tree, internal openings.
- Module3User: indicators dashboard, attrition summary and scores, skill gaps, forecasts, scenarios.

Each simulated user signs in once with a fictional demo account of one role (employee, manager or
HR) and then loops over the endpoints that role can really read (the permission model returns 403
for the others, and a benchmark of 403s would measure nothing). Think time 0.5-1.5 s, as in
locustfile.py. Each class sends at most about one write per ten requests, and every write is small:
  - Module 1: PATCH /hr/me/personal with the user's own current values (audit row only).
  - Module 2: POST /talent/performance/feedback/notes (one private note per call).
  - Module 3: POST /analytics/scenarios/simulate (computes a plan, stores nothing).
All accounts and data are fictional (backend/app/seed.py).
"""

from __future__ import annotations

import os
import random
from collections.abc import Callable

from locust import HttpUser, between, tag, task

PASSWORD = os.environ.get("PEOPLEOS_DEMO_PASSWORD", "PeopleOS-demo-2026")
DOMAIN = "corvane.example"
EMPLOYEE = f"ayla.demir@{DOMAIN}"
MANAGER = f"mert.kaya@{DOMAIN}"
HR_SPECIALIST = f"selin.aydin@{DOMAIN}"
HR_ADMIN = f"deniz.arslan@{DOMAIN}"
TERMS = ["kaya", "engineer", "support", "lead", "an", "ar", "product", "finance"]

Step = tuple[int, Callable[["BaseUser"], None]]  # (weight, action)


class BaseUser(HttpUser):
    abstract = True
    wait_time = between(0.5, 1.5)
    # role -> (share of simulated users, account e-mail); shares add up to 100
    roles: list[tuple[int, str]] = []
    steps: dict[str, list[Step]] = {}
    module_tag = ""

    def on_start(self) -> None:
        shares = [s for s, _ in self.roles]
        self.email = random.choices([e for _, e in self.roles], weights=shares)[0]
        r = self.client.post("/api/v1/auth/login", json={"email": self.email, "password": PASSWORD},
                             name="POST /auth/login (setup)")
        r.raise_for_status()
        self.csrf = {"X-PeopleOS-CSRF": self.client.cookies.get("peopleos_csrf", "")}
        me = self.client.get("/api/v1/hr/me", name="GET /hr/me (setup)").json()
        self.employee_id = me["profile"]["id"]
        self.home_city = me["profile"].get("home_city")
        self.pool = [e["id"] for e in self.client.get(
            "/api/v1/directory/employees", params={"limit": 100},
            name="GET /directory/employees (setup)").json()["items"]]
        self.cycle_id = None
        self.run_ids: list[int] = []
        self.req_ids: list[int] = []
        self.report_ids: list[int] = []
        self.setup()
        self._actions = self.steps[self.email]
        self._weights = [w for w, _ in self._actions]

    def setup(self) -> None:
        """Per-module lookups of ids the tasks need (not measured: names end in '(setup)')."""

    def get(self, path: str, name: str, **params: object) -> None:
        self.client.get(path, params=params or None, name=name)

    def step(self) -> None:
        random.choices(self._actions, weights=self._weights)[0][1](self)


# ----------------------------------------------------------------------------- Module 1

def _m1_directory(u: BaseUser) -> None:
    u.get("/api/v1/directory/employees", "GET /directory/employees?q", q=random.choice(TERMS),
          limit=25, offset=random.choice([0, 25, 50]))


def _m1_my_hr(u: BaseUser) -> None:
    u.get("/api/v1/hr/me", "GET /hr/me")


def _m1_timesheet(u: BaseUser) -> None:
    u.get(f"/api/v1/hr/time/timesheets/{u.employee_id}", "GET /hr/time/timesheets/{id} (week)")


def _m1_payslips(u: BaseUser) -> None:
    u.get("/api/v1/hr/payroll/payslips/me", "GET /hr/payroll/payslips/me")


def _m1_team(u: BaseUser) -> None:
    u.get("/api/v1/hr/team", "GET /hr/team")


def _m1_team_time(u: BaseUser) -> None:
    u.get("/api/v1/hr/time/team", "GET /hr/time/team")


def _m1_employee(u: BaseUser) -> None:
    u.get(f"/api/v1/hr/employees/{random.choice(u.pool)}", "GET /hr/employees/{id}")


def _m1_runs(u: BaseUser) -> None:
    u.get("/api/v1/hr/payroll/runs", "GET /hr/payroll/runs")


def _m1_run_detail(u: BaseUser) -> None:
    if u.run_ids:
        u.get(f"/api/v1/hr/payroll/runs/{random.choice(u.run_ids)}", "GET /hr/payroll/runs/{id}")


def _m1_org(u: BaseUser) -> None:
    u.get("/api/v1/hr/org/tree", "GET /hr/org/tree")


def _m1_write(u: BaseUser) -> None:
    u.client.patch("/api/v1/hr/me/personal", json={"home_city": u.home_city or "Berlin"},
                   headers=u.csrf, name="PATCH /hr/me/personal (write)")


class Module1User(BaseUser):
    module_tag = "m1"
    roles = [(60, EMPLOYEE), (20, MANAGER), (20, HR_ADMIN)]
    steps = {
        EMPLOYEE: [(3, _m1_my_hr), (3, _m1_timesheet), (1, _m1_payslips), (2, _m1_directory),
                   (1, _m1_write)],
        MANAGER: [(3, _m1_team), (2, _m1_team_time), (2, _m1_my_hr), (2, _m1_directory),
                  (1, _m1_timesheet)],
        HR_ADMIN: [(4, _m1_directory), (2, _m1_employee), (1, _m1_runs), (3, _m1_run_detail),
                   (1, _m1_org)],
    }

    def setup(self) -> None:
        if self.email == HR_ADMIN:
            runs = self.client.get("/api/v1/hr/payroll/runs", name="GET /hr/payroll/runs (setup)")
            self.run_ids = [r["id"] for r in runs.json()]

    @tag("m1")
    @task
    def work(self) -> None:
        self.step()


# ----------------------------------------------------------------------------- Module 2

def _m2_requisitions(u: BaseUser) -> None:
    u.get("/api/v1/talent/recruiting/requisitions", "GET /talent/recruiting/requisitions")


def _m2_pipeline(u: BaseUser) -> None:
    if u.req_ids:
        u.get(f"/api/v1/talent/recruiting/requisitions/{random.choice(u.req_ids)}/pipeline",
              "GET /talent/recruiting/requisitions/{id}/pipeline")


def _m2_candidates(u: BaseUser) -> None:
    u.get("/api/v1/talent/recruiting/candidates", "GET /talent/recruiting/candidates",
          limit=25, offset=random.choice([0, 25, 50]))


def _m2_courses(u: BaseUser) -> None:
    u.get("/api/v1/talent/learning/courses", "GET /talent/learning/courses")


def _m2_goals(u: BaseUser) -> None:
    if u.cycle_id is not None:
        u.get("/api/v1/talent/performance/goals/tree", "GET /talent/performance/goals/tree",
              cycle_id=u.cycle_id)


def _m2_openings(u: BaseUser) -> None:
    u.get("/api/v1/talent/career/openings", "GET /talent/career/openings")


def _m2_gaps(u: BaseUser) -> None:
    u.get(f"/api/v1/talent/learning/employees/{u.employee_id}/gaps",
          "GET /talent/learning/employees/{id}/gaps")


def _m2_learning_team(u: BaseUser) -> None:
    u.get("/api/v1/talent/learning/team", "GET /talent/learning/team")


def _m2_write(u: BaseUser) -> None:
    if u.report_ids:
        u.client.post("/api/v1/talent/performance/feedback/notes",
                      json={"to_employee_id": random.choice(u.report_ids),
                            "text": "Benchmark note", "visibility": "private", "kind": "note"},
                      headers=u.csrf, name="POST /talent/performance/feedback/notes (write)")


class Module2User(BaseUser):
    module_tag = "m2"
    roles = [(50, EMPLOYEE), (25, MANAGER), (25, HR_SPECIALIST)]
    steps = {
        EMPLOYEE: [(4, _m2_courses), (3, _m2_goals), (2, _m2_openings), (1, _m2_gaps)],
        MANAGER: [(3, _m2_requisitions), (3, _m2_goals), (2, _m2_courses), (2, _m2_learning_team),
                  (1, _m2_write)],
        HR_SPECIALIST: [(3, _m2_requisitions), (3, _m2_candidates), (2, _m2_pipeline),
                        (2, _m2_courses), (2, _m2_goals)],
    }

    def setup(self) -> None:
        cycles = self.client.get("/api/v1/talent/performance/cycles",
                                 name="GET /talent/performance/cycles (setup)").json()
        # newest open cycle (highest id) is the one the goal tree screen opens by default
        self.cycle_id = max((c["id"] for c in cycles), default=None)
        if self.email in (MANAGER, HR_SPECIALIST):
            reqs = self.client.get("/api/v1/talent/recruiting/requisitions",
                                   name="GET /talent/recruiting/requisitions (setup)").json()
            self.req_ids = [r["id"] for r in reqs[:50]]
        if self.email == MANAGER:
            team = self.client.get("/api/v1/hr/team", name="GET /hr/team (setup)").json()
            self.report_ids = [m["id"] for m in team["members"]
                               if m["id"] != self.employee_id and m.get("direct")][:20]

    @tag("m2")
    @task
    def work(self) -> None:
        self.step()


# ----------------------------------------------------------------------------- Module 3

def _m3_indicators(u: BaseUser) -> None:
    u.get("/api/v1/analytics/indicators", "GET /analytics/indicators")


def _m3_forecasts(u: BaseUser) -> None:
    u.get("/api/v1/analytics/forecasts", "GET /analytics/forecasts")


def _m3_forecast_detail(u: BaseUser) -> None:
    if u.forecast_ids:
        u.get(f"/api/v1/analytics/forecasts/{random.choice(u.forecast_ids)}",
              "GET /analytics/forecasts/{id}")


def _m3_attrition_summary(u: BaseUser) -> None:
    u.get("/api/v1/analytics/attrition/summary", "GET /analytics/attrition/summary")


def _m3_attrition_scores(u: BaseUser) -> None:
    u.get("/api/v1/analytics/attrition/scores", "GET /analytics/attrition/scores")


def _m3_gaps(u: BaseUser) -> None:
    u.get("/api/v1/analytics/skills/gaps", "GET /analytics/skills/gaps")


def _m3_supply(u: BaseUser) -> None:
    u.get("/api/v1/analytics/skills/supply", "GET /analytics/skills/supply")


def _m3_scenarios(u: BaseUser) -> None:
    u.get("/api/v1/analytics/scenarios", "GET /analytics/scenarios")


def _m3_simulate(u: BaseUser) -> None:
    u.client.post("/api/v1/analytics/scenarios/simulate",
                  json={"levers": {"compensation": [{"percent": 3, "scope": "all", "month": 7}],
                                   "hiring": [{"department_id": u.department_id, "month": 6,
                                               "count": 2, "annual_cost_per_hire": 60000}]}},
                  headers=u.csrf, name="POST /analytics/scenarios/simulate (compute, no write)")


class Module3User(BaseUser):
    # Employees have no Module 3 read access (403), so the mix is managers and HR only.
    module_tag = "m3"
    roles = [(40, MANAGER), (40, HR_SPECIALIST), (20, HR_ADMIN)]
    steps = {
        MANAGER: [(4, _m3_indicators), (2, _m3_gaps), (2, _m3_supply)],
        HR_SPECIALIST: [(4, _m3_indicators), (2, _m3_forecasts), (2, _m3_forecast_detail),
                        (2, _m3_attrition_summary), (2, _m3_gaps), (2, _m3_scenarios),
                        (1, _m3_simulate)],
        HR_ADMIN: [(3, _m3_indicators), (2, _m3_attrition_summary), (2, _m3_attrition_scores),
                   (2, _m3_forecasts), (2, _m3_forecast_detail), (2, _m3_gaps), (2, _m3_scenarios),
                   (1, _m3_simulate)],
    }

    def setup(self) -> None:
        self.department_id = self.client.get(
            "/api/v1/directory/departments", name="GET /directory/departments (setup)").json()[0]["id"]
        self.forecast_ids = []
        if self.email != MANAGER:
            fc = self.client.get("/api/v1/analytics/forecasts",
                                 name="GET /analytics/forecasts (setup)").json()
            self.forecast_ids = [f["id"] for f in fc]

    @tag("m3")
    @task
    def work(self) -> None:
        self.step()
