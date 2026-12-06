from decimal import Decimal, ROUND_HALF_UP


def lap_summary(laps: list) -> dict:
    if not isinstance(laps, list):
        raise TypeError("laps must be a list")

    total_dist_m = 0.0
    total_dur_s = 0.0
    valid_hrs = []

    for lap in laps:
        if not isinstance(lap, dict):
            raise ValueError("Each lap must be a dict")
        if not all(k in lap for k in ("distance_m", "duration_s", "avg_hr")):
            raise ValueError("Missing keys in lap")

        d = lap["distance_m"]
        t = lap["duration_s"]
        h = lap["avg_hr"]

        if isinstance(d, bool) or not isinstance(d, (int, float)) or d < 0:
            raise ValueError("Invalid distance_m")
        if isinstance(t, bool) or not isinstance(t, (int, float)) or t <= 0:
            raise ValueError("Invalid duration_s")
        if h is not None:
            if isinstance(h, bool) or not isinstance(h, int) or h < 0:
                raise ValueError("Invalid avg_hr")

        total_dist_m += d
        total_dur_s += t
        if h is not None:
            valid_hrs.append((t, h))

    count = len(laps)

    dist_km_exact = total_dist_m / 1000.0
    distance_km = float(Decimal(str(dist_km_exact)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    duration_s = int(Decimal(str(total_dur_s)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))

    if total_dist_m == 0:
        pace = None
    else:
        sec_per_km_exact = total_dur_s / (total_dist_m / 1000.0)
        sec_per_km_rounded = int(Decimal(str(sec_per_km_exact)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        minutes = sec_per_km_rounded // 60
        seconds = sec_per_km_rounded % 60
        pace = f"{minutes}:{seconds:02d}"

    if not valid_hrs:
        avg_hr = None
    else:
        weighted_sum = sum(d * h for d, h in valid_hrs)
        total_dur_valid = sum(d for d, _ in valid_hrs)
        avg_hr_exact = weighted_sum / total_dur_valid
        avg_hr = int(Decimal(str(avg_hr_exact)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))

    return {
        "count": count,
        "distance_km": distance_km,
        "duration_s": duration_s,
        "pace": pace,
        "avg_hr": avg_hr
    }
