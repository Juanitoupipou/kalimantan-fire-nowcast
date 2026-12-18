"""Read the risk files written by the notebook (docs/data) and answer "what is the risk here on this day?".
No Telegram code here, so it can be tested on its own."""
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

NAMES = {0: "Low", 1: "Moderate", 2: "High", 3: "Extreme"}
ICONS = {0: "🟢", 1: "🟡", 2: "🟠", 3: "🔴"}
ADVICE = {
    0: "Low fire risk in your area for the next day.",
    1: "Moderate fire risk in your area. Avoid burning vegetation or waste.",
    2: "High fire risk in your area. Do not burn anything outdoors and watch local alerts.",
    3: "Extreme fire risk in your area. Do not burn anything, prepare masks against smoke "
       "and follow the instructions of local authorities (BPBD).",
}


class RiskData:
    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        self.meta = json.loads((self.dir / "meta.json").read_text())
        self.step = self.meta["grid_step"]
        self.cells = {c[0]: (c[1], c[2]) for c in self.meta["cells"]}
        self._by_key = {self._key(la, lo): cid for cid, (la, lo) in self.cells.items()}
        self.dates = self.meta["dates"]
        self.demo_dates = self.meta.get("demo_dates", [])
        self.disclaimer = self.meta["disclaimer"]

    @staticmethod
    def _key(lat, lon):
        return f"{lat:.2f},{lon:.2f}"

    def cell_at(self, lat, lon):
        """Id of the grid cell containing the point, or None outside the study area."""
        cl = round(lat / self.step) * self.step
        co = round(lon / self.step) * self.step
        return self._by_key.get(self._key(cl, co))

    @lru_cache(maxsize=64)
    def day(self, d):
        return json.loads((self.dir / "days" / f"{d}.json").read_text())

    def risk(self, cell, d):
        """dict(level, name, p, reasons, fire_next_day) for a cell on a day (data of day d -> risk for d+1)."""
        day = self.day(d)
        entry = next((e for e in day["risk"] if e[0] == cell), None)
        level = entry[2] if entry else 0
        return dict(level=level, name=NAMES[level], p=entry[1] if entry else None,
                    reasons=entry[3] if entry else [], fire_next_day=cell in day["fires_next_day"])

    def nearest_date(self, d):
        """First available date on or after d (only dry-season days are exported)."""
        later = [x for x in self.dates if x >= d]
        return later[0] if later else self.dates[-1]

    @staticmethod
    def next_day(d):
        return (date.fromisoformat(d) + timedelta(days=1)).isoformat()

    def message(self, cell, d, show_outcome=True):
        """Text sent to a user for their cell and day."""
        if cell is None:
            return "📍 This location is outside the study area (land cells of Borneo)."
        r = self.risk(cell, d)
        lat, lon = self.cells[cell]
        lines = [f"{ICONS[r['level']]} *{r['name']} fire risk* for {self.next_day(d)}",
                 f"Area: cell {lat:.2f}°, {lon:.2f}° (≈ 28 × 28 km)", "", ADVICE[r["level"]]]
        if r["p"] is not None:
            lines.append(f"Model probability: {r['p'] * 100:.1f} %")
        if r["reasons"]:
            lines += ["", "Main reasons:"] + [f"• {x}" for x in r["reasons"]]
        if show_outcome:
            lines += ["", "✅ A fire was indeed detected here the next day." if r["fire_next_day"]
                      else "No fire was detected here the next day."]
        lines += ["", f"_{self.disclaimer}_"]
        return "\n".join(lines)
