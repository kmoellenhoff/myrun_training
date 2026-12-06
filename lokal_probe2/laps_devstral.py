def lap_summary(laps: list) -> dict:
    if not isinstance(laps, list):
        raise TypeError

    count = 0
    total_distance_m = 0.0
    total_duration_s = 0.0
    total_hr_weighted = 0.0
    total_hr_duration = 0.0

    for lap in laps:
        if not isinstance(lap, dict):
            raise ValueError

        if "distance_m" not in lap or "duration_s" not in lap or "avg_hr" not in lap:
            raise ValueError

        distance_m = lap["distance_m"]
        duration_s = lap["duration_s"]
        avg_hr = lap["avg_hr"]

        if not isinstance(distance_m, (int, float)) or isinstance(distance_m, bool):
            raise ValueError
        if not isinstance(duration_s, (int, float)) or isinstance(duration_s, bool):
            raise ValueError
        if avg_hr is not None and (not isinstance(avg_hr, int) or isinstance(avg_hr, bool)):
            raise ValueError

        if distance_m < 0:
            raise ValueError
        if duration_s <= 0:
            raise ValueError
        if avg_hr is not None and (avg_hr < 0 or avg_hr != int(avg_hr)):
            raise ValueError

        count += 1
        total_distance_m += distance_m
        total_duration_s += duration_s

        if avg_hr is not None:
            total_hr_weighted += avg_hr * duration_s
            total_hr_duration += duration_s

    total_distance_km = round(total_distance_m / 1000, 2)
    if total_distance_km == int(total_distance_km):
        total_distance_km = int(total_distance_km)
    total_duration_s_rounded = int(total_duration_s + 0.5) if total_duration_s >= 0 else int(total_duration_s - 0.5)

    pace = None
    if total_distance_m > 0:
        seconds_per_km = (total_duration_s + 0.5) / total_distance_m * 1000
        minutes = int(seconds_per_km // 60)
        seconds = int(seconds_per_km % 60)
        if seconds == 60:
            minutes += 1
            seconds = 0
        pace = f"{minutes}:{seconds:02d}"

    avg_hr = None
    if total_hr_duration > 0:
        avg_hr = int((total_hr_weighted / total_hr_duration) + 0.5)

    return {
        "count": count,
        "distance_km": total_distance_km,
        "duration_s": total_duration_s_rounded,
        "pace": pace,
        "avg_hr": avg_hr,
    }
