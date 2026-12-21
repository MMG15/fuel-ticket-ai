"""Generate synthetic fuel-ticket images + ground-truth labels.

All data is invented (no real company, truck or station). Output:
  sample_data/tickets/*.png   images to upload or send to Claude
  sample_data/labels/*.json   ground truth, used by FakeExtractor and the eval
  sample_data/trips.json      truck, loaded flag and GPS position per ticket
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1] / "sample_data"
STATIONS = [
    ("YPF Ruta 40 Km 12", -31.5375, -68.5364),
    ("Shell Av. Libertador", -31.5351, -68.5386),
    ("Axion Rawson", -31.5703, -68.5233),
]


def font(size: int):
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "cour.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def ar(n: float) -> str:
    """Argentine number format: 1.234,56"""
    return f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def draw_ticket(path: Path, station: str, d: date, liters: float, price: float,
                total: float, odometer: int | None) -> None:
    img = Image.new("L", (520, 640), 250)
    g = ImageDraw.Draw(img)
    f, big = font(22), font(28)
    y = 30
    for text, fnt in [
        (station.upper(), big), ("CUIT 30-00000000-0", f), ("-" * 34, f),
        (f"FECHA {d:%d/%m/%Y}", f), ("PRODUCTO  GASOIL G2", f),
        (f"LITROS    {ar(liters)}", f), (f"PRECIO/L  $ {ar(price)}", f), ("-" * 34, f),
        (f"TOTAL     $ {ar(total)}", big), ("-" * 34, f),
    ]:
        g.text((30, y), text, fill=20, font=fnt)
        y += 48 if fnt is big else 40
    if odometer is not None:
        g.text((30, y + 20), f"KM: {odometer}", fill=60, font=big)  # handwritten-style
    img = img.rotate(random.uniform(-3, 3), expand=True, fillcolor=200)
    img.save(path)


def main() -> None:
    random.seed(7)
    (ROOT / "tickets").mkdir(parents=True, exist_ok=True)
    (ROOT / "labels").mkdir(parents=True, exist_ok=True)
    trips = []
    trucks = {"TRK-01": 120_000, "TRK-02": 85_000}
    day, n = date(2026, 11, 2), 0
    for step in range(8):
        for truck, odo in trucks.items():
            n += 1
            loaded = step % 2 == 0
            km = random.randint(520, 600)
            rate = 0.36 if loaded else 0.27  # L/km
            liters = round(km * rate * random.uniform(0.96, 1.04), 2)
            if truck == "TRK-02" and step == 7:
                liters = round(liters * 1.45, 2)  # suspicious refuel
            price = 1450.0
            total = round(liters * price, 2)
            odo += km
            trucks[truck] = odo
            name, lat, lon = random.choice(STATIONS)
            stem = f"ticket_{n:02d}"
            label = {
                "station_name": name, "ticket_date": str(day), "liters": liters,
                "price_per_liter": price, "total_amount": total, "odometer_km": odo,
                "station_lat": lat, "station_lon": lon,
            }
            truck_pos = (lat + 0.002, lon + 0.002)
            if truck == "TRK-01" and step == 4:
                truck_pos = (lat + 0.2, lon)  # truck ~22 km away from the station
            draw_ticket(ROOT / "tickets" / f"{stem}.png", name, day, liters, price, total, odo)
            (ROOT / "labels" / f"{stem}.json").write_text(json.dumps(label, indent=2))
            trips.append({"file": f"{stem}.png", "truck_id": truck, "loaded": loaded,
                          "truck_lat": truck_pos[0], "truck_lon": truck_pos[1]})
            day += timedelta(days=1)
    (ROOT / "trips.json").write_text(json.dumps(trips, indent=2))
    print(f"wrote {n} tickets to {ROOT}")


if __name__ == "__main__":
    main()
