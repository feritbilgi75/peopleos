"""Draw the work assignment of Table 10 at random, but repeatably.

Run: python -I docs/report/assign_work.py

Rule: 8 units, 4 members. Each member owns 2 units and reviews 2 units.
Nobody reviews a unit they own. The seed is fixed, so the result is the same on every run.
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
    "Core HR fixture adapter and directory",
    "Web client shell and design system",
    "Module 4: HR Copilot",
    "Module 4: workflow engine",
    "Module 4: decision support and engagement",
    "Architecture documents, report, benchmark",
]


def draw() -> list[tuple[str, str, str]]:
    rng = random.Random(SEED)
    order = MEMBERS[:]
    rng.shuffle(order)
    owners = [order[i % len(order)] for i in range(len(UNITS))]

    slots = [m for m in MEMBERS for _ in range(2)]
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
