# SPDX-License-Identifier: EUPL-1.2
"""Geplante Garmin-FIT-Laufworkouts in das MyRun-Workout-Modell übertragen."""

from garmin_fit_sdk import Decoder, Stream

from .model import Block, Message, Repeat, Segment, Workout, WorkoutError, slugify


def _fit_segment(step: dict, number: int, warnings: list[str], sport: str = "run") -> Segment:
    duration_type = step.get("duration_type")
    if duration_type not in ("time", "distance"):
        raise WorkoutError(f"FIT-Schritt {number}: Art der Dauer ({duration_type}) wird nicht unterstützt.")
    notes = step.get("notes")
    messages = [Message(0, notes[:200])] if isinstance(notes, str) and notes.strip() else []
    segment = Segment(label=step.get("wkt_step_name") or f"Schritt {number}",
                      duration_s=step.get("duration_time") if duration_type == "time" else None,
                      distance_m=step.get("duration_distance") if duration_type == "distance" else None,
                      speed_mode="hold", messages=messages)

    if sport == "bike":
        if duration_type != "time":
            raise WorkoutError(f"FIT-Schritt {number}: Radworkouts benötigen eine Zeitdauer.")
        power_targets = []
        for prefix in ("", "secondary_"):
            target = step.get(f"{prefix}target_type")
            if target == "power":
                zone = step.get(f"{prefix}target_power_zone")
                low, high = (step.get(f"{prefix}custom_target_power_{bound}") for bound in ("low", "high"))
                if zone not in (None, 0) or any(type(v) is not int or v < 0 for v in (low, high)):
                    raise WorkoutError(f"FIT-Schritt {number}: Leistungszone oder ungültiger Leistungsbereich wird nicht unterstützt.")
                if low > high or (low <= 1000) != (high <= 1000):
                    raise WorkoutError(f"FIT-Schritt {number}: Ungültiger oder gemischter Leistungsbereich.")
                power_targets.append((low, high))
            elif target not in (None, "open"):
                raise WorkoutError(f"FIT-Schritt {number}: Rad-Zieltyp {target} wird nicht unterstützt.")
        if len(power_targets) > 1:
            raise WorkoutError(f"FIT-Schritt {number}: Mehrere Leistungsziele werden nicht unterstützt.")
        if power_targets:
            low, high = power_targets[0]
            if low <= 1000:
                segment.speed_mode = "power_pct"
                segment.power_pct_start = segment.power_pct_end = (low + high) / 2
            else:
                segment.speed_mode = "power_absolute"
                segment.power_w_start = segment.power_w_end = (low + high) / 2 - 1000
            if low != high:
                warnings.append(f"FIT-Schritt {number}: Mittelwert des Leistungsbereichs als Sollwert übernommen.")
        return segment

    for prefix in ("", "secondary_"):
        target = step.get(f"{prefix}target_type")
        if target == "speed" and segment.speed_mode == "hold":
            low = step.get(f"{prefix}custom_target_speed_low")
            high = step.get(f"{prefix}custom_target_speed_high")
            zone = step.get(f"{prefix}target_speed_zone")
            if zone in (None, 0) and low is not None and high is not None and 0 < low <= high:
                segment.speed_mode = "absolute"
                segment.speed_kmh_start = segment.speed_kmh_end = (low + high) / 2 * 3.6
                if low != high:
                    warnings.append(f"FIT-Schritt {number}: Mittelwert des Tempobereichs als Solltempo übernommen.")
                continue
        if target not in (None, "open"):
            warnings.append(f"FIT-Schritt {number}: Zieltyp {target} wurde nicht als Laufbandvorgabe übernommen.")
    return segment


def import_fit(data: bytes, filename: str = "", *, workout_id: str | None = None) -> tuple[Workout, list[str]]:
    try:
        buffer = bytearray(data)
        valid = Decoder(Stream.from_byte_array(buffer)).check_integrity()
        messages, errors = Decoder(Stream.from_byte_array(buffer)).read() if valid else ({}, ["Integritätsprüfung"])
    except Exception:
        raise WorkoutError("FIT-Datei konnte nicht gelesen werden.") from None
    if errors:
        raise WorkoutError("FIT-Datei ist beschädigt oder ungültig.")
    file_ids = messages.get("file_id_mesgs", [])
    if len(file_ids) != 1 or file_ids[0].get("type") != "workout":
        raise WorkoutError("FIT-Datei muss ein geplantes Workout enthalten. Bitte den Planexport verwenden.")
    workouts = messages.get("workout_mesgs", [])
    if len(workouts) != 1 or workouts[0].get("sport") not in ("running", "cycling"):
        raise WorkoutError("FIT-Datei muss ein Lauf- oder Rad-Workout enthalten.")
    sport = "bike" if workouts[0].get("sport") == "cycling" else "run"
    steps = messages.get("workout_step_mesgs", [])
    header = workouts[0]
    if not steps or len(steps) != header.get("num_valid_steps"):
        raise WorkoutError("FIT-Workout enthält keine vollständige Liste der Schritte.")
    if {step.get("message_index") for step in steps} != set(range(len(steps))):
        raise WorkoutError("FIT-Workout enthält ungültige oder doppelte Schrittindizes.")

    warnings: list[str] = []
    # Schlüssel ist der erste FIT-Schritt des Blocks; der Endindex umfasst
    # auch den zugehörigen Wiederholungsschritt.
    blocks: dict[int, tuple[int, Block]] = {}
    for step in sorted(steps, key=lambda item: item["message_index"]):
        index = step["message_index"]
        if step.get("duration_type") == "repeat_until_steps_cmplt":
            first = step.get("duration_step")
            count = step.get("repeat_steps")
            if not isinstance(first, int) or not 0 <= first < index or not isinstance(count, int):
                raise WorkoutError(f"FIT-Schritt {index + 1}: Ungültige Wiederholung.")
            # Ein Wiederholungsanfang muss eine Blockgrenze treffen. So werden
            # überlappende, nicht korrekt geschachtelte FIT-Bereiche abgelehnt.
            starts = [i for i in blocks if first <= i < index]
            cursor = first
            for start in starts:
                if start != cursor:
                    raise WorkoutError(f"FIT-Schritt {index + 1}: Ungültiger Beginn der Wiederholung.")
                cursor = blocks[start][0] + 1
            if cursor != index:
                raise WorkoutError(f"FIT-Schritt {index + 1}: Ungültiger Beginn der Wiederholung.")
            segments = [blocks[i][1] for i in starts]
            for i in starts:
                del blocks[i]
            blocks[first] = (index, Repeat(count, segments))
        else:
            blocks[index] = (index, _fit_segment(step, index + 1, warnings, sport))

    name = (header.get("wkt_name") or filename.rsplit(".", 1)[0] or "FIT-Laufworkout").strip()
    workout = Workout(id=workout_id or slugify(name), name=name, blocks=[block for _, block in blocks.values()], source="fit", sport=sport)
    workout.validate()
    return workout, warnings
