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
    "app.modules.experience.copilot.intents",
    "app.modules.experience.copilot.text",
    "app.modules.experience.copilot.knowledge",
    "app.modules.experience.decision.scoring",
    "app.modules.experience.engagement.sentiment",
    "app.modules.experience.engagement.aggregation",
    "app.core.clock",
    "app.core.exceptions",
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
