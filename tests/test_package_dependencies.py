"""Keep domain rules independent of orchestration, clients and persistence."""

import ast
from graphlib import TopologicalSorter

from norsk_lexicon.formats.paths import K_REPO_ROOT


def test_package_imports_expect_acyclic_dependencies_and_independent_domain():
    source = K_REPO_ROOT / "src/norsk_lexicon"
    dependencies = {}
    for path in source.rglob("*.py"):
        package = path.relative_to(source).parts[0]
        dependencies.setdefault(package, set())
        for node in ast.walk(ast.parse(path.read_text())):
            modules = collect_imports(node)
            for module in modules:
                if not module.startswith("norsk_lexicon."):
                    continue
                target = module.split(".")[1]
                if target != package:
                    dependencies[package].add(target)
    assert dependencies["domain"] <= {"formats", "resources"}
    assert dependencies["resources"] == set()
    assert set(TopologicalSorter(dependencies).static_order()) == set(dependencies)


def collect_imports(node):
    if isinstance(node, ast.ImportFrom):
        return [node.module or ""]
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    return []
