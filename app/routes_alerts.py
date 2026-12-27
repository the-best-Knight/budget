"""Phone alerts for the device you're on. Off until you turn them on there. Not in the demo."""
from datetime import date

from fastapi import APIRouter, Depends, Request

from . import auth
from .core import ctx
from .models.alerts import AlertsIn, DeviceIn
from .routes_budget import over_limit
from .services import alerts as alerts_service

router = APIRouter()


@router.get("/api/me/alerts")
def alerts_key(c=Depends(ctx)):
    """This server's public key, which the browser needs to turn alerts on."""
    return {"key": alerts_service.public_key(c[0])}


@router.post("/api/me/alerts/status")
def alerts_status(body: DeviceIn, request: Request, c=Depends(ctx)):
    conn, hh = c
    return alerts_service.status(conn, hh, request.state.user["id"], body.endpoint)


@router.put("/api/me/alerts")
def alerts_on(body: AlertsIn, request: Request, c=Depends(ctx)):
    conn, hh = c
    month = date.today().strftime("%Y-%m")
    alerts_service.turn_on(conn, hh, request.state.user["id"], auth.session_hash(request), body.model_dump(), over_limit(conn, hh, month), month)
    return {"ok": True}


@router.post("/api/me/alerts/off")
def alerts_off(body: DeviceIn, request: Request, c=Depends(ctx)):
    conn, hh = c
    alerts_service.turn_off(conn, hh, request.state.user["id"], body.endpoint)
    return {"ok": True}


@router.post("/api/me/alerts/test")
def alerts_test(body: DeviceIn, request: Request, c=Depends(ctx)):
    conn, hh = c
    alerts_service.send_test(conn, hh, request.state.user["id"], body.endpoint)
    return {"ok": True}
