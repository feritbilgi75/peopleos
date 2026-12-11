"""QA-MOD-001 / QA-MOD-002: architectural conformance checks on the import graph.

These tests encode the dependency rules of the Uses and Layered views
(docs/architecture/MODULE_VIEWS.md). A violating import fails the build, so the
documented architecture cannot silently drift from the code.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app"

# Composition root: allowed to know everything (wires modules together).
COMPOSITION_ROOT = {
    "app.main",
    "app.api",
    "app.container",
    "app.models_registry",
    "app.seed",
    "app.worker",
}

# Pure domain files: no web framework, no ORM, no HTTP-validation library.
DOMAIN_FILES = {
    "app.platform.identity.permissions",
    "app.platform.audit.domain",
    "app.modules.core_hr.policy",
    "app.modules.core_hr.ports",
    "app.modules.talent.ports",
    "app.modules.experience.ports",
    "app.modules.experience.reference_data",
    "app.modules.experience.workflows.state_machine",
    "app.modules.experience.workflows.forms",
    "app.modules.experience.workflows.policy",
    "app.modules.experience.workflows.documents",
    "app.modules.experience.copilot.intents",
    "app.modules.experience.copilot.text",
    "app.modules.experience.copilot.knowledge",
    "app.modules.experience.decision.scoring",
    "app.modules.experience.engagement.sentiment",
    "app.modules.experience.engagement.aggregation",
    "app.core.clock",
    "app.core.exceptions",
    # Module 1 (MODULE1_PLAN.md section 2.2)
    "app.modules.core_hr.events",
    "app.modules.core_hr.hris.domain",
    "app.modules.core_hr.org.domain",
    "app.modules.core_hr.attendance.domain",
    "app.modules.core_hr.payroll.domain",
    "app.modules.core_hr.payroll.calc",
    "app.modules.core_hr.ess.domain",
    # Module 2 (MODULE2_PLAN.md section 2.3)
    "app.modules.talent.hooks",
    "app.modules.talent.recruiting.policy",
    "app.modules.talent.recruiting.screening",
    "app.modules.talent.recruiting.pipeline",
    "app.modules.talent.recruiting.vocabulary",
    "app.modules.talent.lifecycle.policy",
    "app.modules.talent.lifecycle.checklist",
    "app.modules.talent.lifecycle.ports",
    "app.modules.talent.performance.policy",
    "app.modules.talent.performance.goals",
    "app.modules.talent.performance.cycle",
    "app.modules.talent.performance.feedback",
    "app.modules.talent.learning.policy",
    "app.modules.talent.learning.levels",
    "app.modules.talent.learning.recommend",
    "app.modules.talent.career.policy",
    "app.modules.talent.career.potential",
    # Module 3 (MODULE3_PLAN.md section 2.1)
    "app.modules.analytics.domain",
    "app.modules.analytics.policy",
    "app.modules.analytics.ports",
    "app.modules.analytics.dashboard.metrics",
    "app.modules.analytics.planning.forecast",
    "app.modules.analytics.planning.scenario",
    "app.modules.analytics.planning.staffing",
    "app.modules.analytics.planning.policy",
    "app.modules.analytics.attrition.ml",
    "app.modules.analytics.attrition.features",
    "app.modules.analytics.attrition.fairness",
    "app.modules.analytics.skills.gaps",
    "app.modules.analytics.skills.supply",
    "app.modules.analytics.skills.matching",
}

# Uses view: which business module may import which (always through `ports`).
# Edges point down this order only: core_hr <- talent <- experience <- analytics.
MODULE_DEPENDENCIES = {
    "app.modules.core_hr": set(),
    "app.modules.talent": {"app.modules.core_hr"},
    "app.modules.experience": {"app.modules.core_hr", "app.modules.talent"},
    "app.modules.analytics": {
        "app.modules.core_hr",
        "app.modules.talent",
        "app.modules.experience",
    },
}

# Table prefix per business module (ADR-004).
TABLE_PREFIXES = {
    "app.modules.core_hr": "hr_",
    "app.modules.talent": "ta_",
    "app.modules.experience": "xp_",
    "app.modules.analytics": "pa_",
}
FRAMEWORK_PREFIXES = ("fastapi", "starlette", "sqlalchemy", "pydantic", "httpx", "uvicorn")

# Public interfaces other packages may import from a platform package.
PLATFORM_PUBLIC = {
    "app.platform.identity": {"permissions", "deps", "accounts"},
    "app.platform.notifications": {"service"},
    "app.platform.audit": {"service", "domain"},
    "app.platform.catalogue": set(),
}


def _module_name(path: Path) -> str:
    rel = path.relative_to(APP.parent).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _imports() -> dict[str, set[str]]:
    graph: dict[str, set[str]] = defaultdict(set)
    for path in APP.rglob("*.py"):
        mod = _module_name(path)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                graph[mod].update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                graph[mod].add(node.module)
                graph[mod].update(f"{node.module}.{a.name}" for a in node.names)
    return graph


GRAPH = _imports()


def _package(mod: str) -> str:
    """Top-level architectural unit: app.core | app.platform.<x> | app.modules.<x>."""
    parts = mod.split(".")
    if len(parts) >= 3 and parts[1] in ("platform", "modules"):
        return ".".join(parts[:3])
    return ".".join(parts[:2])


def test_graph_is_not_empty() -> None:
    assert len(GRAPH) > 20


@pytest.mark.parametrize("mod", sorted(DOMAIN_FILES))
def test_domain_has_no_framework_imports(mod: str) -> None:
    bad = {i for i in GRAPH[mod] if i.startswith(FRAMEWORK_PREFIXES)}
    assert not bad, f"{mod} (domain) imports framework code: {bad}"


PERSISTENCE_MARKERS = (".models", ".repository", ".adapters", "app.core.db", "app.container")


@pytest.mark.parametrize("mod", sorted(DOMAIN_FILES))
def test_domain_does_not_import_persistence_or_wiring(mod: str) -> None:
    """A pure file also stays free of ORM models, repositories, adapters and the container."""
    bad = {
        i
        for i in GRAPH[mod]
        if i.startswith("app.") and any(marker in i for marker in PERSISTENCE_MARKERS)
    }
    assert not bad, f"{mod} (domain) imports persistence or wiring code: {bad}"


def test_every_unlisted_module_file_that_is_pure_is_a_known_infrastructure_file() -> None:
    """A new pure-looking domain file must be added to DOMAIN_FILES (or named here).

    Files named api/service/models/repository/adapters/seed/deps/schemas are layers, not
    domain. Any other module file without framework imports must be listed, so a new rules
    file cannot slip in unchecked.
    """
    layers = {"api", "service", "models", "repository", "adapters", "seed", "deps", "schemas"}
    known_pure_infrastructure = {
        "app.modules.experience.providers.deterministic",
        "app.modules.experience.providers.factory",
        "app.modules.experience.providers.openai_compatible",
        "app.modules.talent.performance.feedback_service",  # reads ORM rows: application layer
    }
    unlisted = []
    for mod, deps in GRAPH.items():
        if not mod.startswith("app.modules.") or mod in DOMAIN_FILES:
            continue
        name = mod.rsplit(".", 1)[-1]
        if name in layers or name == "__init__" or name.startswith("seed"):
            continue
        if mod in known_pure_infrastructure:
            continue
        if not any(i.startswith(FRAMEWORK_PREFIXES) for i in deps):
            unlisted.append(mod)
    assert not unlisted, f"Pure-looking files missing from DOMAIN_FILES: {sorted(unlisted)}"


def test_application_services_do_not_depend_on_http() -> None:
    services = [m for m in GRAPH if m.endswith(".service")]
    assert services
    for mod in services:
        bad = {i for i in GRAPH[mod] if i.startswith(("fastapi", "starlette"))}
        assert not bad, f"{mod} (application layer) imports HTTP framework: {bad}"


def test_core_kernel_depends_on_nothing_above_it() -> None:
    for mod, deps in GRAPH.items():
        if mod.startswith("app.core"):
            bad = {d for d in deps if d.startswith(("app.platform", "app.modules"))}
            assert not bad, f"{mod} (core kernel) imports upper layers: {bad}"


def test_platform_does_not_depend_on_business_modules() -> None:
    for mod, deps in GRAPH.items():
        if mod.startswith("app.platform"):
            bad = {d for d in deps if d.startswith("app.modules")}
            assert not bad, f"{mod} (platform) imports a business module: {bad}"


def test_cross_package_imports_use_public_interfaces_only() -> None:
    violations = []
    for mod, deps in GRAPH.items():
        if mod in COMPOSITION_ROOT:
            continue
        src_pkg = _package(mod)
        for dep in deps:
            if not dep.startswith(("app.platform.", "app.modules.")):
                continue
            dst_pkg = _package(dep)
            if dst_pkg == src_pkg:
                continue
            sub = dep[len(dst_pkg) + 1 :].split(".")[0] if dep != dst_pkg else ""
            if dst_pkg.startswith("app.modules."):
                allowed = {"ports"}  # business modules talk to each other via ports only
            else:
                allowed = PLATFORM_PUBLIC.get(dst_pkg, set())
            if sub not in allowed:
                violations.append(f"{mod} -> {dep}")
    assert not violations, "Non-public cross-package imports:\n" + "\n".join(violations)


def test_only_adapters_and_repositories_touch_other_modules_tables() -> None:
    """ORM models of a package are imported only inside that package (data ownership)."""
    for mod, deps in GRAPH.items():
        if mod in COMPOSITION_ROOT:
            continue
        for dep in deps:
            if dep.endswith(".models") or ".models." in dep:
                owner = _package(dep)
                assert owner == _package(mod) or owner == "app.core", (
                    f"{mod} reads tables owned by {owner}"
                )


def test_every_domain_file_exists() -> None:
    missing = sorted(m for m in DOMAIN_FILES if m not in GRAPH)
    assert not missing, f"DOMAIN_FILES lists modules that do not exist: {missing}"


def test_business_modules_follow_the_dependency_matrix() -> None:
    modules = {_package(m) for m in GRAPH if m.startswith("app.modules.")}
    assert modules == set(MODULE_DEPENDENCIES), "add the new module to MODULE_DEPENDENCIES"
    violations = []
    for mod, deps in GRAPH.items():
        if not mod.startswith("app.modules."):
            continue
        src = _package(mod)
        for dep in deps:
            if not dep.startswith("app.modules."):
                continue
            dst = _package(dep)
            if dst != src and dst not in MODULE_DEPENDENCIES[src]:
                violations.append(f"{mod} -> {dep}")
    assert not violations, "Imports outside the dependency matrix:\n" + "\n".join(violations)


def test_tables_use_their_module_prefix() -> None:
    from app.models_registry import Base

    wrong = []
    for mapper in Base.registry.mappers:
        pkg = _package(mapper.class_.__module__)
        table = str(mapper.local_table.name)
        prefix = TABLE_PREFIXES.get(pkg)
        if prefix is not None and not table.startswith(prefix):
            wrong.append(f"{table} (owned by {pkg}, expected {prefix})")
    assert not wrong, "Tables with the wrong prefix:\n" + "\n".join(wrong)


def test_alembic_has_a_single_head() -> None:
    """Parallel work packages each add a revision; the lead merges heads before release."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(APP.parent / "alembic.ini"))
    cfg.set_main_option("script_location", str(APP.parent / "migrations"))
    heads = ScriptDirectory.from_config(cfg).get_heads()
    assert len(heads) == 1, f"More than one Alembic head: {heads}. Run `alembic merge heads`."


def test_no_cycles_between_packages() -> None:
    edges: dict[str, set[str]] = defaultdict(set)
    for mod, deps in GRAPH.items():
        if mod in COMPOSITION_ROOT or not mod.startswith("app."):
            continue
        for dep in deps:
            dst = _package(dep)
            if dep.startswith("app.") and dst != _package(mod) and dst not in COMPOSITION_ROOT:
                edges[_package(mod)].add(dst)

    visiting, done = set(), set()

    def visit(node: str, trail: list[str]) -> None:
        if node in done:
            return
        assert node not in visiting, "Package cycle: " + " -> ".join([*trail, node])
        visiting.add(node)
        for nxt in edges.get(node, ()):
            visit(nxt, [*trail, node])
        visiting.discard(node)
        done.add(node)

    for n in list(edges):
        visit(n, [])
