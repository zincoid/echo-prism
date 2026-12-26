"""AST-based architectural dependency guard and file-size discipline checks."""

import ast
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1] / "app"

FORBIDDEN_INFRA_SDKS = {
    "sqlalchemy",
    "asyncpg",
    "pgvector",
    "alembic",
    "redis",
    "limits",
    "aio_pika",
    "fastapi",
    "sse_starlette",
    "pwdlib",
}

CORE_PACKAGES = {"domain", "datasources", "pipeline", "agent"}
INFRA_SUBPACKAGES = {"db", "redis", "mq", "llm"}


def _iter_imported_roots(py_file: Path) -> list[tuple[int, str]]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imports: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append((node.lineno, node.module))
    return imports


def test_domain_has_zero_external_io_dependencies() -> None:
    domain_dir = APP_ROOT / "domain"
    for py_file in domain_dir.rglob("*.py"):
        for lineno, module in _iter_imported_roots(py_file):
            top = module.split(".")[0]
            assert top not in FORBIDDEN_INFRA_SDKS, (
                f"{py_file.name}:{lineno} imports forbidden SDK '{module}'"
            )
            assert top not in {
                "langchain_core",
                "langchain_openai",
                "langgraph",
                "httpx",
                "polars",
            }, f"{py_file.name}:{lineno} leaks runtime library '{module}' into domain/"
            if top == "app":
                parts = module.split(".")
                assert len(parts) >= 2 and parts[1] == "domain", (
                    f"{py_file.name}:{lineno} imports outward package '{module}'"
                )


def test_core_layers_never_import_infra_services_or_api() -> None:
    for pkg in CORE_PACKAGES:
        pkg_dir = APP_ROOT / pkg
        if not pkg_dir.exists():
            continue
        for py_file in pkg_dir.rglob("*.py"):
            for lineno, module in _iter_imported_roots(py_file):
                top = module.split(".")[0]
                assert top not in FORBIDDEN_INFRA_SDKS, (
                    f"{pkg}/{py_file.name}:{lineno} imports forbidden infra SDK '{module}'"
                )
                if top == "app":
                    sub = module.split(".")[1] if len(module.split(".")) > 1 else ""
                    assert sub not in {"infra", "services", "api"}, (
                        f"{pkg}/{py_file.name}:{lineno} violates inward dependency: '{module}'"
                    )


def test_infra_subpackages_never_cross_import_each_other() -> None:
    infra_dir = APP_ROOT / "infra"
    for sub in INFRA_SUBPACKAGES:
        sub_dir = infra_dir / sub
        if not sub_dir.exists():
            continue
        for py_file in sub_dir.rglob("*.py"):
            for lineno, module in _iter_imported_roots(py_file):
                parts = module.split(".")
                if len(parts) >= 3 and parts[0] == "app" and parts[1] == "infra":
                    target_sub = parts[2]
                    assert target_sub == sub, (
                        f"infra/{sub}/{py_file.name}:{lineno} cross-imports 'infra.{target_sub}'"
                    )
                if len(parts) >= 2 and parts[0] == "app":
                    assert parts[1] not in {
                        "services",
                        "api",
                        "agent",
                        "pipeline",
                        "datasources",
                    }, f"infra/{sub}/{py_file.name}:{lineno} imports upper layer '{module}'"


def test_small_file_readability_budget() -> None:
    for py_file in APP_ROOT.rglob("*.py"):
        line_count = len(py_file.read_text(encoding="utf-8").splitlines())
        assert line_count <= 235, (
            f"{py_file.relative_to(APP_ROOT)} has {line_count} lines (exceeds clean-module cap)"
        )
