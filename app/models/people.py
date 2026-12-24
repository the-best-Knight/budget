"""People: each person's look and layout choices."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


# Only fixed choices, each checked for contrast in light and dark (tests/test_look.py), so nobody
# can pick a combination that makes the page unreadable and lock themselves out of fixing it.
THEMES = ("system", "light", "dark")


ACCENTS = ("blue", "green", "teal", "purple", "orange", "pink")


TEXT_SIZES = ("normal", "large")


ICONS = ("accent",) + ACCENTS + ("gray",)   # profile icon color; "accent" follows the accent color


SURFACES = ("graphite", "classic", "stone", "slate", "sandstone", "granite", "marble", "basalt")


DENSITY = ("comfortable", "compact")


MOTION = ("system", "reduce")


START = ("overview", "purchases", "bills", "subscriptions", "reports")


DEFAULT_PREFS = {"theme": "system", "accent": "green", "surface": "graphite", "text": "normal", "name": "", "icon": "accent",
                 "density": "comfortable", "motion": "system", "start": "overview", "cents": True,
                 "privacy": False, "card": 0, "tools": None, "welcomed": True}


TOOLS = ("goals", "debt", "net", "retire", "trips")


class PrefsIn(BaseModel):
    theme: Literal[THEMES] = "system"
    accent: Literal[ACCENTS] = "green"
    text: Literal[TEXT_SIZES] = "normal"
    name: str = Field(default="", max_length=40)   # display name; blank means use the username
    icon: Literal[ICONS] = "accent"
    surface: Literal[SURFACES] = "graphite"   # the stone background
    density: Literal[DENSITY] = "comfortable"
    motion: Literal[MOTION] = "system"
    start: Literal[START] = "overview"     # which tab opens first
    cents: bool = True                     # False rounds amounts to whole dollars on screen
    privacy: bool = False                  # blur amounts until tapped
    card: int = Field(default=0, ge=0)     # default "Paid with" account; 0 = the last one used
    # Extra tools shown under Plan. None = show the ones that already have something in them.
    tools: Optional[list[Literal[TOOLS]]] = Field(default=None, max_length=len(TOOLS))
    welcomed: bool = True                  # False until a new person has seen the welcome receipt

    @field_validator("name")
    @classmethod
    def tidy(cls, v):
        return " ".join(v.split())
