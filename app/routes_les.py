"""Read pay and TSP numbers from a myPay LES. Nothing is saved here: the page shows what was read,
and the person checks it before pay and TSP are saved through the usual routes."""
import base64
import binascii

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import demo, les
from .core import ctx

router = APIRouter()


class LesIn(BaseModel):
    pdf: str = Field(default="", max_length=(les.MAX_PDF * 4) // 3 + 8)   # the PDF as base64
    sample: bool = False                                                   # the made-up sample instead


@router.post("/api/les/read")
def read_les(body: LesIn, request: Request, c=Depends(ctx)):
    if les.too_many(request.state.user["id"]):
        raise HTTPException(429, "That's a lot of files at once. Wait a few minutes and try again.")
    if body.sample:
        data = les.SAMPLE.read_bytes()
    elif demo.ON:
        raise HTTPException(403, "The demo reads only the sample LES. Use Try the sample.")
    else:
        try:
            data = base64.b64decode(body.pdf, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "Pick the PDF of your LES from myPay.") from None
    body.pdf = ""   # drop the upload as soon as it's decoded
    try:
        found = les.read(data)
    except les.LesError as e:
        raise HTTPException(422, str(e)) from None
    finally:
        del data
    found["sample"] = body.sample
    return found
