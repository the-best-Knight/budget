"""Input shapes for phone alerts."""
from pydantic import BaseModel, Field


class DeviceIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)   # where the browser's push service takes messages for it


class AlertsIn(DeviceIn):
    p256dh: str = Field(min_length=80, max_length=100)
    auth: str = Field(min_length=16, max_length=40)
    bills: bool = True
    over: bool = True
    details: bool = False   # names and amounts on the lock screen
