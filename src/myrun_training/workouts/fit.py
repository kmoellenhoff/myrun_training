# SPDX-License-Identifier: EUPL-1.2
"""Geplante Garmin-FIT-Laufworkouts in das MyRun-Workout-Modell übertragen."""

from garmin_fit_sdk import Decoder, Stream

from .model import Block, Message, Repeat, Segment, Workout, WorkoutError, slugify


def _fit_segment(step: dict, number: int, warnings: list[str]) -> Segment:
    duration_type = step.get("duration_type")
    if duration_type not in ("time", "distance"):
        raise WorkoutError(f"FIT-Schritt {number}: Art der Dauer ({duration_type}) wird nicht unterstützt.")
    notes = step.get("notes")
    messages = [Message(0, notes[:200])] if isinstance(notes, str) and notes.strip() else []
    segment = Segment(label=step.get("wkt_step_name") or f"Schritt {number}",
                      duration_s=step.get("duration_time") if duration_type == "time" else None,
                      distance_m=step.get("duration_distance") if duration_type == "distance" else None,
                      speed_mode="hold", messages=messages)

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
    if len(workouts) != 1 or workouts[0].get("sport") != "running":
        raise WorkoutError("FIT-Datei muss ein Lauf-Workout enthalten.")
    steps = messages.get("workout_step_mesgs", [])
    header = workouts[0]
    if not steps or len(steps) != header.get("num_valid_steps"):
        raise WorkoutError("FIT-Workout enthält keine vollständige Liste der Schritte.")
    if {step.get("message_index") for step in steps} != set(range(len(steps))):
        raise WorkoutError("FIT-Workout enthält ungültige oder doppelte Schrittindizes.")

    warnings: list[str] = []
    blocks: dict[int, Block] = {}
    for step in sorted(steps, key=lambda item: item["message_index"]):
        index = step["message_index"]
        if step.get("duration_type") == "repeat_until_steps_cmplt":
            first = step.get("duration_step")
            count = step.get("repeat_steps")
            if not isinstance(first, int) or not 0 <= first < index or not isinstance(count, int):
                raise WorkoutError(f"FIT-Schritt {index + 1}: Ungültige Wiederholung.")
            segments = [blocks.get(i) for i in range(first, index)]
            if not all(isinstance(segment, Segment) for segment in segments):
                raise WorkoutError(f"FIT-Schritt {index + 1}: Verschachtelte Wiederholung wird nicht unterstützt.")
            for i in range(first, index):
                del blocks[i]
            blocks[index] = Repeat(count, segments)
        else:
            blocks[index] = _fit_segment(step, index + 1, warnings)

    name = (header.get("wkt_name") or filename.rsplit(".", 1)[0] or "FIT-Laufworkout").strip()
    workout = Workout(id=workout_id or slugify(name), name=name, blocks=list(blocks.values()), source="fit")
    workout.validate()
    return workout, warnings
