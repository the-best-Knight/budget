"""A DomainError reaches the page as the same JSON an HTTPException gives."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main
from app.errors import Conflict, DomainError, NotFound


def test_the_app_registers_the_domain_error_handler():
    assert main.app.exception_handlers.get(DomainError) is main._domain_error


def test_domain_errors_become_the_usual_json_reply():
    app = FastAPI()   # a bare app with main's handler, so the real app gets no test route
    app.add_exception_handler(DomainError, main._domain_error)
    errors = {"rule": DomainError("The parts need to add up."), "missing": NotFound(), "busy": Conflict("Open it again first.")}

    @app.get("/boom/{kind}")
    def boom(kind: str):
        raise errors[kind]

    c = TestClient(app)
    got = {k: c.get(f"/boom/{k}") for k in errors}
    assert (got["rule"].status_code, got["rule"].json()) == (422, {"detail": "The parts need to add up."})
    assert got["missing"].status_code == 404 and "wasn't found" in got["missing"].json()["detail"]
    assert (got["busy"].status_code, got["busy"].json()) == (409, {"detail": "Open it again first."})
