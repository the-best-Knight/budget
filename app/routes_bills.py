"""Bills found in purchases: saying yes or no to a suggestion. The suggestions come with GET /api/state."""
from datetime import date

from fastapi import APIRouter, Depends

from .core import ctx
from .models.bills import FoundAddIn, FoundIn
from .services import subscriptions as subscriptions_service

router = APIRouter()


@router.post("/api/found-bills/add", status_code=201)
def add_found(body: FoundAddIn, c=Depends(ctx)):
    conn, hh = c
    return subscriptions_service.add_found(conn, hh, body.key, body.kind, date.today())


@router.post("/api/found-bills/dismiss")
def dismiss_found(body: FoundIn, c=Depends(ctx)):
    conn, hh = c
    subscriptions_service.dismiss_found(conn, hh, body.key)
    return {"ok": True}


@router.post("/api/found-bills/restore")
def restore_found(body: FoundIn, c=Depends(ctx)):
    """Undo a no."""
    conn, hh = c
    subscriptions_service.undismiss_found(conn, hh, body.key)
    return {"ok": True}
