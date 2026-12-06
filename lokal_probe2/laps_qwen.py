import math

def lap_summary(laps: list) -> dict:
    if not isinstance(laps, list):
        raise TypeError("laps must be a list")
    
    if len(laps) == 0:
        return {"count": 0, "distance_km": 0.0, "duration_s": 0, "pace": None, "avg_hr": None}
    
    count = 0
    total_distance_m = 0.0
    total_duration_s = 0.0
    total_hr_duration = 0.0
    total_hr = 0.0
    
    for lap in laps:
        if not isinstance(lap, dict):
            raise ValueError("Each lap must be a dictionary")
        
        required_keys = {"distance_m", "duration_s", "avg_hr"}
        if not required_keys.issubset(lap.keys()):
            raise ValueError("Each lap must contain distance_m, duration_s and avg_hr")
        
        distance_m = lap["distance_m"]
        duration_s = lap["duration_s"]
        avg_hr = lap["avg_hr"]
        
        # Validate distance_m
        if not isinstance(distance_m, (int, float)) or distance_m < 0:
            raise ValueError("distance_m must be a number >= 0")
        
        # Validate duration_s
        if not isinstance(duration_s, (int, float)) or duration_s <= 0:
            raise ValueError("duration_s must be a number > 0")
        
        # Validate avg_hr
        if avg_hr is not None:
            if not isinstance(avg_hr, int) or avg_hr < 0:
                raise ValueError("avg_hr must be an integer >= 0 or None")
        
        count += 1
        total_distance_m += distance_m
        total_duration_s += duration_s
        
        if avg_hr is not None:
            total_hr += avg_hr * duration_s
            total_hr_duration += duration_s
    
    # Calculate results
    distance_km = total_distance_m / 1000.0
    # Round distance_km to 2 decimal places (away from zero for .5)
    # Using math.floor with +0.5 then divide by 100 to get proper rounding
    distance_km_rounded = (math.floor(distance_km * 100 + 0.5)) / 100.0
    
    # Round duration_s up to nearest integer
    duration_s = math.ceil(total_duration_s)
    
    # Calculate pace
    if distance_km == 0:
        pace = None
    else:
        seconds_per_km = total_duration_s / distance_km
        # Round seconds_per_km up to nearest integer (away from zero for .5)
        seconds_per_km_rounded = math.ceil(seconds_per_km)
        minutes = int(seconds_per_km_rounded // 60)
        seconds = int(seconds_per_km_rounded % 60)
        pace = f"{minutes}:{seconds:02d}"
    
    # Calculate avg_hr
    if total_hr_duration == 0:
        avg_hr = None
    else:
        weighted_avg = total_hr / total_hr_duration
        # Round up to nearest integer (away from zero for .5)
        avg_hr = math.ceil(weighted_avg)
    
    return {
        "count": count,
        "distance_km": distance_km_rounded,
        "duration_s": duration_s,
        "pace": pace,
        "avg_hr": avg_hr
    }
