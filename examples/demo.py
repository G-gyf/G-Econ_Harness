"""Synthetic panel, complete cases and pooled OLS with an intercept."""
import csv
from pathlib import Path
from random import Random
from statistics import mean


def simulate():
    rng = Random(29)
    for firm in range(1, 13):
        for year in range(2020, 2025):
            debt = round(rng.uniform(.15, .8), 4)
            roa = round(.12 - .08 * debt + rng.gauss(0, .02), 5)
            yield f"SIM{firm:02}", year, debt, "" if (firm + year) % 17 == 0 else roa


def main():
    target = Path(__file__).with_name("synthetic.csv")
    if not target.exists():
        with target.open("x", encoding="utf8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["firm", "year", "leverage", "roa"])
            writer.writerows(simulate())
    with target.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({(r["firm"], r["year"]) for r in rows}) == 60
    data = [(float(r["leverage"]), float(r["roa"])) for r in rows
            if r["leverage"] and r["roa"]]
    x, y = map(mean, zip(*data))
    slope = sum((a-x)*(b-y) for a, b in data) / sum((a-x)**2 for a, b in data)
    print(f"rows={len(rows)}  used={len(data)}  dropped={len(rows)-len(data)}")
    print(f"intercept={y-slope*x:.6f}  leverage={slope:.6f}")


if __name__ == "__main__":
    main()
