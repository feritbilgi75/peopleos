"""Draw the work assignment of the report (allocation view) at random, but repeatably.

Run: python -I docs/report/assign_work.py

Rule: 12 units, 4 members. Each member owns 3 units and reviews 3 units.
Nobody reviews a unit they own. The seed is fixed, so the result is the same on every run.
The draw is a plan for ownership. It is not a record of who wrote what.
"""

import random

SEED = 20261127

MEMBERS = [
    "Mert Okhan İbrahimağaoğlu",
    "Hüseyin Deniz Kurtulan",
    "Burakhan Kaldırım",
    "Ferit Bilgi",
]

UNITS = [
    "Kernel, deployment and CI",
    "Identity, audit and security tests",
    "Web client shell and design system",
    "Architecture documents, report, benchmark",
    "Module 1: HRIS, organisation and directory",
    "Module 1: time and leave, payroll, self-service",
    "Module 2: recruiting, onboarding and offboarding",
    "Module 2: performance, learning, careers",
    "Module 3: dashboard, forecasts, scenarios",
    "Module 3: attrition and skills",
    "Module 4: HR Copilot and decision support",
    "Module 4: workflow engine and engagement",
]

PER_MEMBER = len(UNITS) // len(MEMBERS)


def draw() -> list[tuple[str, str, str]]:
    rng = random.Random(SEED)
    order = MEMBERS[:]
    rng.shuffle(order)
    owners = [order[i % len(order)] for i in range(len(UNITS))]

    slots = [m for m in MEMBERS for _ in range(PER_MEMBER)]
    while True:
        rng.shuffle(slots)
        if all(o != r for o, r in zip(owners, slots)):
            break
    return list(zip(UNITS, owners, slots))


if __name__ == "__main__":
    rows = draw()
    for unit, owner, reviewer in rows:
        print(f"{unit} | owner: {owner} | reviewer: {reviewer}")
    for m in MEMBERS:
        owns = sum(1 for _, o, _ in rows if o == m)
        reviews = sum(1 for _, _, r in rows if r == m)
        print(f"{m}: owns {owns}, reviews {reviews}")
