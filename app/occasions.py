"""
The occasions a gift can be sent for. Mirrors src/data/occasions.ts in the React app.

Thalis saved before occasions existed have no "occasion" in their content: they are Diwali thalis.
"""

from dataclasses import dataclass
from typing import Any, Literal

OccasionId = Literal["diwali", "birthday", "christmas", "new-year"]
DEFAULT_OCCASION: OccasionId = "diwali"


@dataclass(frozen=True)
class Occasion:
    label: str  # "Diwali"
    gift: str  # what the sender builds: "Diwali thali", "birthday box"…
    emoji: str
    wish: str  # closing line of the receipt email


OCCASIONS: dict[str, Occasion] = {
    "diwali": Occasion("Diwali", "Diwali thali", "🪔", "Wishing you a bright and happy Diwali"),
    "birthday": Occasion("Birthday", "birthday box", "🎂", "Thank you for making someone's birthday special"),
    "christmas": Occasion("Christmas", "Christmas hamper", "🎄", "Wishing you a merry Christmas"),
    "new-year": Occasion("New Year", "New Year hamper", "🎆", "Wishing you a happy New Year"),
}


def occasion_of(content: dict[str, Any] | None) -> Occasion:
    key = (content or {}).get("occasion") or DEFAULT_OCCASION
    return OCCASIONS.get(key, OCCASIONS[DEFAULT_OCCASION])
