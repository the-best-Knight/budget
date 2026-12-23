"""The domain layer stays free of web and database code (CLAUDE.md, "Domain-driven design").

A domain module may import the standard library, other domain modules and app.errors. Nothing
else from the app, and never FastAPI, Pydantic, Starlette, sqlite3 or sqlcipher3."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"

# Pure modules that are domain code but haven't moved into app/domain yet (refactor plan, step 5).
# They follow the same rules from today.
IN_PLACE = {"budget", "plans", "rules"}

FORBIDDEN = {"fastapi", "pydantic", "starlette", "sqlite3", "sqlcipher3", "httpx", "requests", "urllib"}
ALLOWED_APP = {"errors", "domain"} | IN_PLACE


def _domain_files():
    yield from sorted((APP / "domain").glob("*.py"))
    for name in sorted(IN_PLACE):
        yield APP / f"{name}.py"


def _problems(path):
    tree = ast.parse(path.read_text(), filename=str(path))
    in_package = path.parent.name == "domain"
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                if top in FORBIDDEN:
                    found.append(a.name)
                if top == "app" and a.name.split(".")[1:2] and a.name.split(".")[1] not in ALLOWED_APP:
                    found.append(a.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level == 0:
                top = mod.split(".")[0]
                if top in FORBIDDEN or (top == "app" and (mod.split(".")[1:2] or [""])[0] not in ALLOWED_APP):
                    found.append(mod)
                continue
            # relative: from inside app/domain, one dot is the domain package and two dots is app
            up = node.level - (1 if in_package else 0)
            if up <= 0:
                continue   # another domain module
            names = [mod.split(".")[0]] if mod else [a.name for a in node.names]
            found += ["." * node.level + n for n in names if n not in ALLOWED_APP]
        elif isinstance(node, ast.Attribute) and node.attr == "environ":
            found.append("os.environ")
    return found


def test_domain_modules_import_no_web_or_database_code():
    bad = {p.relative_to(APP).as_posix(): _problems(p) for p in _domain_files()}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, f"Domain code must not import these: {bad}"


def test_the_check_catches_a_web_import(tmp_path):
    (tmp_path / "domain").mkdir()
    f = tmp_path / "domain" / "x.py"
    f.write_text("from fastapi import HTTPException\nfrom .. import db\nimport os\nos.environ.get('A')\n")
    assert _problems(f) == ["fastapi", "..db", "os.environ"]


def _imports(path):
    tree = ast.parse(path.read_text(), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module or ""


def test_repositories_and_services_import_no_web_code():
    files = sorted((APP / "repos").glob("*.py")) + sorted((APP / "services").glob("*.py"))
    bad = {p.relative_to(APP).as_posix(): [m for m in _imports(p) if m.split(".")[0] in {"fastapi", "pydantic", "starlette"}]
           for p in files}
    assert not {k: v for k, v in bad.items() if v}
