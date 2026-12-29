import ast
from collections.abc import Iterator
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2] / "app"
QUEUE = "app.services.enrichment_queue"


def imported_names(path: Path) -> Iterator[str]:
    """Yields every module or name the file imports, as an absolute dotted path."""
    package = path.relative_to(APP_DIR.parent).parent.parts
    for node in ast.walk(ast.parse(path.read_bytes())):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = list(package[: len(package) - node.level + 1]) if node.level else []
            if node.module:
                parts.append(node.module)
            module = ".".join(parts)
            yield module
            yield from (f"{module}.{alias.name}" for alias in node.names)


def test_only_the_worker_imports_the_enrichment_queue() -> None:
    queue_file = APP_DIR / "services" / "enrichment_queue.py"
    assert queue_file.is_file()
    files = [
        path
        for path in APP_DIR.rglob("*.py")
        if path != queue_file and not path.is_relative_to(APP_DIR / "worker")
    ]
    assert files

    importers = [str(path.relative_to(APP_DIR)) for path in files if QUEUE in imported_names(path)]

    assert importers == []
