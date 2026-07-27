from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd


def generate(output_dir: Optional[Path] = None) -> tuple[Path, Path]:
    rng = np.random.default_rng(20260725)
    start = pd.Timestamp("2026-01-01")
    rows = []
    for day_index in range(120):
        current_date = start + pd.Timedelta(days=day_index)
        weekend = current_date.weekday() >= 5
        season = 1 + 0.08 * np.sin(day_index / 18)
        trend = 1 + day_index * 0.0015
        for hour in range(24):
            if rng.random() < 0.012:
                continue
            if hour < 8 or hour > 22:
                # Ночью остаётся редкая низкая посещаемость, но такие часы не
                # проходят порог active_hours (положительны менее чем в 10% дней).
                value = 1 if rng.random() < 0.05 else 0
            elif hour < 11:
                profile = 16 + (hour - 8) * 4
            elif hour < 16:
                profile = 24
            else:
                profile = 30 - abs(hour - 19) * 3
            if 8 <= hour <= 22:
                day_factor = 1.18 if weekend else 1.0
                value = max(
                    1, round(profile * day_factor * season * trend + rng.normal(0, 2.2))
                )
            if 8 <= hour <= 22 and rng.random() < 0.003:
                value *= 3
            timestamp = current_date + pd.Timedelta(
                hours=hour, minutes=int(rng.choice([0, 0, 0, 20, 35]))
            )
            rows.append({"timestamp": timestamp, "visitors": value})
            if rng.random() < 0.008:
                rows.append(
                    {
                        "timestamp": timestamp + pd.Timedelta(minutes=10),
                        "visitors": max(0, value // 3),
                    }
                )

    output = output_dir or Path(__file__).resolve().parents[2] / "data"
    output.mkdir(parents=True, exist_ok=True)
    demo_path = output / "demo_attendance.csv"
    invalid_path = output / "invalid_attendance.csv"
    pd.DataFrame(rows).to_csv(demo_path, index=False, date_format="%Y-%m-%d %H:%M:%S")
    pd.DataFrame(
        [
            {"timestamp": "2026-01-01 08:00:00", "visitors": "12"},
            {"timestamp": "не дата", "visitors": "5"},
            {"timestamp": "2026-01-01 09:00:00", "visitors": "-3"},
            {"timestamp": "", "visitors": "8"},
            {"timestamp": "2026-01-01 10:00:00", "visitors": "много"},
        ]
    ).to_csv(invalid_path, index=False)
    return demo_path, invalid_path


if __name__ == "__main__":
    demo, invalid = generate()
    print(f"Созданы файлы: {demo}, {invalid}")
