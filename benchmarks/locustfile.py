"""PeopleOS backend load test (QA-PERF-001, QAS-PERF-1/2).

Three user classes, selected by class name and tag via run_benchmarks.sh:
- ReaderUser: signs in once, then a mixed read workload of ordinary (non-LLM) endpoints.
- LoginUser:  repeatedly signs in and out (measures scrypt-bound authentication cost).
- ExperienceUser: Module 4 workload. The Copilot endpoint is reported under its own name
  so its latency is measured separately from ordinary reads (QA-PERF-003). The Copilot
  runs the deterministic provider; no external language model is called.

All accounts are the fictional demo accounts from backend/app/seed.py.
"""

from __future__ import annotations

import os
import random

from locust import HttpUser, between, tag, task

PASSWORD = os.environ.get("PEOPLEOS_DEMO_PASSWORD", "PeopleOS-demo-2026")
ACCOUNTS = [
    "ayla.demir@corvane.example",
    "mert.kaya@corvane.example",
    "selin.aydin@corvane.example",
    "deniz.arslan@corvane.example",
]
TERMS = ["kaya", "engineer", "support", "lead", "an", "ar", "product", "finance"]


class ReaderUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        r = self.client.post("/api/v1/auth/login",
                             json={"email": random.choice(ACCOUNTS), "password": PASSWORD},
                             name="POST /auth/login (setup)")
        r.raise_for_status()
        self.employee_ids = [e["id"] for e in self.client.get(
            "/api/v1/directory/employees", params={"limit": 100},
            name="GET /directory/employees (setup)").json()["items"]]

    @tag("read")
    @task(3)
    def me(self) -> None:
        self.client.get("/api/v1/me", name="GET /me")

    @tag("read")
    @task(1)
    def modules(self) -> None:
        self.client.get("/api/v1/modules", name="GET /modules")

    @tag("read")
    @task(4)
    def search(self) -> None:
        self.client.get("/api/v1/directory/employees",
                        params={"q": random.choice(TERMS), "limit": 25,
                                "offset": random.choice([0, 25, 50])},
                        name="GET /directory/employees?q")

    @tag("read")
    @task(3)
    def profile(self) -> None:
        self.client.get(f"/api/v1/directory/employees/{random.choice(self.employee_ids)}",
                        name="GET /directory/employees/{id}")

    @tag("read")
    @task(1)
    def departments(self) -> None:
        self.client.get("/api/v1/directory/departments", name="GET /directory/departments")


class LoginUser(HttpUser):
    wait_time = between(0.5, 1.0)

    @tag("login")
    @task
    def login_logout(self) -> None:
        r = self.client.post("/api/v1/auth/login",
                             json={"email": random.choice(ACCOUNTS), "password": PASSWORD},
                             name="POST /auth/login")
        if r.ok:
            csrf = self.client.cookies.get("peopleos_csrf", "")
            self.client.post("/api/v1/auth/logout", headers={"X-PeopleOS-CSRF": csrf},
                             name="POST /auth/logout")
        self.client.cookies.clear()


QUESTIONS = [
    "How many annual leave days do I have left?",
    "When is my next salary paid?",
    "Can I carry over unused holidays?",
    "Do I need a medical certificate when I am sick?",
    "Can I work from another country for a month?",
    "What is the status of my requests?",
    "Is dental covered by the health insurance?",
]
APPROVERS = {"mert.kaya@corvane.example", "selin.aydin@corvane.example",
             "deniz.arslan@corvane.example"}


class ExperienceUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        self.email = random.choice(ACCOUNTS)
        r = self.client.post("/api/v1/auth/login", json={"email": self.email, "password": PASSWORD},
                             name="POST /auth/login (setup)")
        r.raise_for_status()
        self.csrf = {"X-PeopleOS-CSRF": self.client.cookies.get("peopleos_csrf", "")}

    @tag("experience")
    @task(3)
    def ask(self) -> None:
        self.client.post("/api/v1/copilot/ask", json={"question": random.choice(QUESTIONS)},
                         headers=self.csrf, name="POST /copilot/ask (deterministic)")

    @tag("experience")
    @task(2)
    def my_requests(self) -> None:
        self.client.get("/api/v1/workflows/requests/mine", name="GET /workflows/requests/mine")

    @tag("experience")
    @task(2)
    def inbox(self) -> None:
        if self.email in APPROVERS:
            self.client.get("/api/v1/workflows/inbox", name="GET /workflows/inbox")

    @tag("experience")
    @task(2)
    def notifications(self) -> None:
        self.client.get("/api/v1/notifications", name="GET /notifications")

    @tag("experience")
    @task(1)
    def surveys(self) -> None:
        self.client.get("/api/v1/engagement/surveys", name="GET /engagement/surveys")

    @tag("experience")
    @task(1)
    def policies(self) -> None:
        self.client.get("/api/v1/policies", name="GET /policies")

    @tag("experience")
    @task(1)
    def submit(self) -> None:
        self.client.post("/api/v1/workflows/requests",
                         json={"definition_key": "general_request",
                               "payload": {"subject": "Benchmark", "details": "Load test"}},
                         headers=self.csrf, name="POST /workflows/requests")
