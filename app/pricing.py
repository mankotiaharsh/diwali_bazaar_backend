"""
Item price list — the single source of truth for what each gift (thali, box or hamper) costs.

Keys are "item" for plain items and "item:design" for items with several designs.
The frontend shows these prices (via /api/config) but the bill is always computed here.
Anything not listed costs nothing; the defaults the recipient sees for missing designs are all free.
"""

from dataclasses import dataclass
from typing import Any

FREE = 0
TEN = 1000  # paise

# key: (display name, price in paise)
CATALOG: dict[str, tuple[str, int]] = {
    # ── Diwali ──
    # Plain items
    "dry-fruits": ("Dry Fruits", TEN),
    # Diya — all free
    "diya:mitti": ("Mitti Diya", FREE),
    "diya:golden": ("Golden Deepak", FREE),
    "diya:rangoli": ("Rangoli Diya", FREE),
    # Mithai
    "mithai:laddoo": ("Besan Laddoo", FREE),
    "mithai:soan-papdi": ("Soan Papdi", FREE),
    "mithai:jalebi": ("Jalebi", TEN),
    "mithai:kaju-katli": ("Kaju Katli", TEN),
    "mithai:gulab-jamun": ("Gulab Jamun", TEN),
    "mithai:rasgulla": ("Rasgulla", TEN),
    # Patakhe
    "patakhe:phuljhadi": ("Phuljhadi", FREE),
    "patakhe:pencil": ("Colour Pencil", FREE),
    "patakhe:anaar": ("Anaar", TEN),
    "patakhe:chakri": ("Chakri", TEN),
    "patakhe:rocket": ("Rocket", TEN),
    "patakhe:sutli-bomb": ("Sutli Bomb", TEN),
    # Phool
    "phool:genda": ("Genda", FREE),
    "phool:gulab": ("Gulab", FREE),
    "phool:kamal": ("Kamal", TEN),
    "phool:mogra": ("Mogra", TEN),
    "phool:mala": ("Genda Mala", TEN),
    "phool:pankhudi": ("Gulab Pankhudi", TEN),
    # Chocolate (on every occasion's shelf)
    "chocolate:milk": ("Milk Chocolate", FREE),
    "chocolate:dark": ("Dark Chocolate", FREE),
    "chocolate:box": ("Gift Box", TEN),
    "chocolate:truffles": ("Truffles", TEN),
    "chocolate:coins": ("Chocolate Coins", TEN),
    # Sajavat
    "sajavat:kandil": ("Akash Kandil", FREE),
    "sajavat:toran": ("Toran", FREE),
    "sajavat:rangoli": ("Rangoli", TEN),
    "sajavat:lights": ("Fairy Lights", TEN),
    "sajavat:candles": ("Candles", TEN),
    "sajavat:charan": ("Lakshmi Charan", TEN),
    # Pooja samagri — all free
    "pooja:moli": ("Moli", FREE),
    "pooja:roli": ("Roli Tika", FREE),
    "pooja:akshat": ("Akshat", FREE),
    "pooja:haldi-kumkum": ("Haldi Kumkum", FREE),
    "pooja:agarbatti": ("Agarbatti", FREE),
    "pooja:kapoor": ("Kapoor", FREE),
    "pooja:kalash": ("Kalash", FREE),
    "pooja:ghanti": ("Ghanti", FREE),
    # ── Birthday ──
    "cake:chocolate": ("Chocolate Cake", FREE),
    "cake:strawberry": ("Strawberry Cake", FREE),
    "cake:rainbow": ("Rainbow Cake", TEN),
    "balloons:bunch": ("Balloon Bunch", FREE),
    "balloons:heart": ("Heart Balloon", FREE),
    "balloons:star": ("Star Balloon", TEN),
    "party:hat": ("Party Hat", FREE),
    "party:popper": ("Party Popper", FREE),
    "party:confetti": ("Confetti", TEN),
    "treats:cupcake": ("Cupcake", FREE),
    "treats:ice-cream": ("Ice Cream", FREE),
    "treats:donut": ("Donut", TEN),
    "gifts:surprise": ("Surprise Box", FREE),
    "gifts:teddy": ("Teddy Bear", TEN),
    "gifts:bouquet": ("Bouquet", TEN),
    # ── Christmas ──
    "tree:classic": ("Christmas Tree", FREE),
    "tree:snowy": ("Snowy Tree", FREE),
    "tree:golden": ("Golden Tree", TEN),
    "ornaments:bauble": ("Bauble", FREE),
    "ornaments:star": ("Christmas Star", FREE),
    "ornaments:bell": ("Jingle Bells", TEN),
    "ornaments:wreath": ("Wreath", TEN),
    "xmas-treats:candy-cane": ("Candy Cane", FREE),
    "xmas-treats:gingerbread": ("Gingerbread Man", FREE),
    "xmas-treats:plum-cake": ("Plum Cake", TEN),
    "santa:hat": ("Santa Hat", FREE),
    "santa:stocking": ("Stocking", FREE),
    "santa:snowman": ("Snowman", TEN),
    # ── New Year ──
    "midnight:clock": ("Midnight Clock", FREE),
    "midnight:banner": ("New Year Banner", FREE),
    "midnight:disco-ball": ("Disco Ball", TEN),
    "fireworks:sparkler": ("Sparkler", FREE),
    "fireworks:fountain": ("Fountain", FREE),
    "fireworks:rocket": ("Sky Rocket", TEN),
    "fireworks:spinner": ("Spinner", TEN),
    "cheers:mocktail": ("Mocktail", FREE),
    "cheers:bubbly": ("Sparkling Bubbly", FREE),
    "cheers:glasses": ("Cheers Glasses", TEN),
    # ── Extras ──
    "photos": ("Photos", TEN),  # one flat price for all the photos in a gift, however many
}


@dataclass(frozen=True)
class BillLine:
    key: str
    name: str
    price_paise: int

    def as_dict(self) -> dict[str, Any]:
        return {"key": self.key, "name": self.name, "price_paise": self.price_paise}


def bill_lines(content: dict[str, Any]) -> list[BillLine]:
    """One line per chosen item/design on the thali, in the order the sender added them, then one for photos (if any)."""
    lines: list[BillLine] = []
    styles: dict[str, list[str]] = content.get("styles") or {}
    for item in content.get("items") or []:
        designs = styles.get(item)
        keys = [f"{item}:{d}" for d in designs] if designs else [item]
        for key in keys:
            name, price = CATALOG.get(key, (key.split(":")[-1].replace("-", " ").title(), FREE))
            lines.append(BillLine(key, name, price))
    photos = content.get("photos") or []
    if photos:
        name, price = CATALOG["photos"]
        lines.append(BillLine("photos", f"{name} ({len(photos)})", price))
    return lines


def public_prices() -> dict[str, int]:
    """Prices in whole rupees for the frontend."""
    return {key: price // 100 for key, (_, price) in CATALOG.items()}
