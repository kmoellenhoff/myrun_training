import decimal
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Dict, Any, Optional

def lap_summary(laps: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Summarize training laps.

    Parameters
    ----------
    laps : list
        List of lap dictionaries. Each dictionary must contain the keys
        'distance_m', 'duration_s', and 'avg_hr'.

    Returns
    -------
    dict
        Summary dictionary with keys:
        - count
        - distance_km
        - duration_s
        - pace
        - avg_hr

    Raises
    ------
    TypeError
        If laps is not a list.
    ValueError
        If any lap is invalid.
    """
    # Validate laps is a list
    if not isinstance(laps, list):
        raise TypeError("laps must be a list")

    # Prepare accumulators
    total_distance_m = Decimal(0)
    total_duration_s = Decimal(0)
    total_hr_dur = Decimal(0)
    total_hr_duration = Decimal(0)
    count = 0

    for lap in laps:
        # Validate lap is a dict
        if not isinstance(lap, dict):
            raise ValueError("each lap must be a dict")

        # Required keys
        required_keys = {"distance_m", "duration_s", "avg_hr"}
        if not required_keys.issubset(lap.keys()):
            raise ValueError("lap missing required keys")

        # Extract values
        d = lap["distance_m"]
        t = lap["duration_s"]
        hr = lap["avg_hr"]

        # Validate distance_m
        if isinstance(d, bool) or isinstance(d, str):
            raise ValueError("distance_m must be a number")
        if not isinstance(d, (int, float)):
            raise ValueError("distance_m must be a number")
        if d < 0:
            raise ValueError("distance_m must be >= 0")

        # Validate duration_s
        if isinstance(t, bool) or isinstance(t, str):
            raise ValueError("duration_s must be a number")
        if not isinstance(t, (int, float)):
            raise ValueError("duration_s must be a number")
        if t <= 0:
            raise ValueError("duration_s must be > 0")

        # Validate avg_hr
        if hr is not None:
            if isinstance(hr, bool) or isinstance(hr, str):
                raise ValueError("avg_hr must be int or None")
            if not isinstance(hr, int):
                raise ValueError("avg_hr must be int or None")
            if hr < 0:
                raise ValueError("avg_hr must be >= 0")

        # Accumulate
        total_distance_m += Decimal(str(d))
        total_duration_s += Decimal(str(t))
        if hr is not None:
            total_hr_dur += Decimal(hr) * Decimal(str(t))
            total_hr_duration += Decimal(str(t))
        count += 1

    # Compute distance_km
    distance_km = (total_distance_m / Decimal(1000)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    distance_km_float = float(distance_km)

    # Compute duration_s
    duration_s_int = int(
        total_duration_s.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )

    # Compute pace
    if distance_km_float == 0:
        pace_str = None
    else:
        # seconds per km
        s_per_km = (
            total_duration_s / Decimal(str(distance_km_float))
        ).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        s_per_km_int = int(s_per_km)
        minutes = s_per_km_int // 60
        seconds = s_per_km_int % 60
        pace_str = f"{minutes}:{seconds:02d}"

    # Compute avg_hr
    if total_hr_duration == 0:
        avg_hr_val = None
    else:
        avg_hr_val = int(
            (total_hr_dur / total_hr_duration).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )

    return {
        "count": count,
        "distance_km": distance_km_float,
        "duration_s": duration_s_int,
        "pace": pace_str,
        "avg_hr": avg_hr_val,
    }
