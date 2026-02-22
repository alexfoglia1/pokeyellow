#!/usr/bin/env python3
"""
midi_to_pokeyellow.py

Converte un MIDI in 4 tracce monofoniche (ridotte) e genera ASM stile PokéYellow/RGBDS:
  octave N
  note C_, L

Dove L è una durata quantizzata in unità di 1/16 di quarto (16th note units).

Dipendenze:
  pip install mido python-rtmidi   (python-rtmidi non sempre serve, mido basta per leggere file)

Uso:
  python midi_to_pokeyellow.py input.mid out_dir

Output:
  out_dir/track1.asm ... track4.asm
"""

from __future__ import annotations
import os
import sys
from dataclasses import dataclass
from typing import List, Tuple, Dict
import mido


NOTE_NAMES_SHARP = ["C_", "C#", "D_", "D#", "E_", "F_", "F#", "G_", "G#", "A_", "A#", "B_"]

@dataclass(frozen=True)
class Interval:
    start: int   # ticks
    end: int     # ticks (end > start)
    note: int    # midi note number 0..127


def midi_note_to_gb(note_num: int) -> Tuple[str, int]:
    """
    MIDI note -> (GB note name, octave)
    MIDI 60 = C4. In molti engine GB, octave 4 è un riferimento sensato.
    Qui usiamo octave = (note_num // 12) - 1 (standard scientific pitch).
    """
    name = NOTE_NAMES_SHARP[note_num % 12]
    octave = (note_num // 12) - 1
    return name, octave


def extract_intervals(track: mido.MidiTrack) -> List[Interval]:
    """Estrae intervalli nota (start,end,note) in ticks assoluti da una traccia MIDI."""
    abs_t = 0
    note_on_time: Dict[int, int] = {}  # note_num -> start_tick
    intervals: List[Interval] = []

    for msg in track:
        abs_t += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            # Se la stessa nota è già "on", chiudiamo la precedente (MIDI sporco) e riapriamo.
            if msg.note in note_on_time:
                start = note_on_time[msg.note]
                if abs_t > start:
                    intervals.append(Interval(start=start, end=abs_t, note=msg.note))
            note_on_time[msg.note] = abs_t

        elif msg.type in ("note_off", "note_on") and (msg.type == "note_off" or msg.velocity == 0):
            if msg.note in note_on_time:
                start = note_on_time.pop(msg.note)
                if abs_t > start:
                    intervals.append(Interval(start=start, end=abs_t, note=msg.note))

    # Chiudi eventuali note rimaste appese (MIDI senza note_off finali)
    for note, start in note_on_time.items():
        end = abs_t
        if end > start:
            intervals.append(Interval(start=start, end=end, note=note))

    intervals.sort(key=lambda x: (x.start, x.end, x.note))
    return intervals


def reduce_to_monophonic_highest(intervals: List[Interval]) -> List[Interval]:
    """
    Riduce una lista di intervalli potenzialmente polifonici a una linea monofonica,
    scegliendo la nota più alta (pitch massimo) durante sovrapposizioni/accordi.
    Implementazione sweep-line: ogni volta che cambia la nota "dominante", spezza il segmento.
    """
    if not intervals:
        return []

    # Eventi: (time, kind, note) kind: +1 start, -1 end
    events: List[Tuple[int, int, int]] = []
    for itv in intervals:
        events.append((itv.start, +1, itv.note))
        events.append((itv.end,   -1, itv.note))

    # Ordina: prima end poi start allo stesso tick? Meglio: end prima, così evita note di durata 0.
    events.sort(key=lambda x: (x[0], x[1]))

    active: Dict[int, int] = {}  # note -> count (può capitare)
    out: List[Interval] = []
    cur_note: int | None = None
    cur_start: int | None = None
    last_time: int = events[0][0]

    def current_highest() -> int | None:
        if not active:
            return None
        return max(active.keys())

    for t, kind, note in events:
        if t != last_time:
            dom = current_highest()
            # Se c'è una nota dominante, emetti il segmento [last_time, t]
            if dom is not None:
                # Se sta continuando la stessa nota, la prolunghiamo implicitamente
                if cur_note is None:
                    cur_note = dom
                    cur_start = last_time
                elif dom != cur_note:
                    # chiudi la precedente
                    assert cur_start is not None
                    if last_time > cur_start:
                        out.append(Interval(start=cur_start, end=last_time, note=cur_note))
                    cur_note = dom
                    cur_start = last_time
            else:
                # Nessuna nota attiva -> chiudi eventuale nota corrente
                if cur_note is not None and cur_start is not None:
                    if last_time > cur_start:
                        out.append(Interval(start=cur_start, end=last_time, note=cur_note))
                cur_note = None
                cur_start = None

            last_time = t

        # Aggiorna insieme attivo
        if kind == +1:
            active[note] = active.get(note, 0) + 1
        else:
            if note in active:
                active[note] -= 1
                if active[note] <= 0:
                    del active[note]

    # Flush finale
    end_time = events[-1][0]
    if cur_note is not None and cur_start is not None and end_time > cur_start:
        out.append(Interval(start=cur_start, end=end_time, note=cur_note))

    # Merge segmenti adiacenti con stessa nota (pulizia)
    merged: List[Interval] = []
    for itv in out:
        if not merged:
            merged.append(itv)
            continue
        prev = merged[-1]
        if prev.note == itv.note and prev.end == itv.start:
            merged[-1] = Interval(start=prev.start, end=itv.end, note=prev.note)
        else:
            merged.append(itv)

    return merged


def quantize_duration_ticks(duration_ticks: int, ticks_per_beat: int, grid_div: int = 16) -> int:
    """
    Quantizza una durata in ticks su griglia 1/grid_div di quarto (default 1/16).
    Ritorna la durata in 'unità di griglia' (>=1).
    """
    unit = ticks_per_beat / grid_div
    if unit <= 0:
        return 1
    q = int(round(duration_ticks / unit))
    return max(1, q)


def pick_top_note_tracks(mid: mido.MidiFile, top_n: int = 4) -> List[int]:
    """
    Seleziona gli indici delle tracce con più eventi note_on (velocity>0),
    ignorando in pratica le tracce meta.
    """
    scores = []
    for i, tr in enumerate(mid.tracks):
        cnt = 0
        for msg in tr:
            if msg.type == "note_on" and getattr(msg, "velocity", 0) > 0:
                cnt += 1
        scores.append((cnt, i))

    scores.sort(reverse=True)  # più note = più probabile sia "musica"
    chosen = [i for cnt, i in scores if cnt > 0][:top_n]
    return chosen


def write_pokeyellow_asm(intervals: List[Interval], ticks_per_beat: int, out_path: str, label: str):
    """
    Scrive un file .asm con note + cambi octave.
    """
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    lines: List[str] = []
    lines.append(f"; Auto-generated from MIDI")
    lines.append(f"; Durate quantizzate in unità di 1/16 di quarto (grid=16).")
    lines.append(f"; Dovrai adattare notetype/tempo all'engine PokéYellow.")
    lines.append("")
    lines.append(f"{label}::")

    cur_oct: int | None = None
    for itv in intervals:
        dur_ticks = itv.end - itv.start
        dur_q = quantize_duration_ticks(dur_ticks, ticks_per_beat, grid_div=16)
        name, octv = midi_note_to_gb(itv.note)

        if cur_oct != octv:
            lines.append(f"\toctave {octv}")
            cur_oct = octv

        lines.append(f"\tnote {name}, {dur_q}")

    lines.append("\tendchannel")
    lines.append("")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    if len(sys.argv) < 3:
        print("Uso: python midi_to_pokeyellow.py input.mid out_dir")
        sys.exit(1)

    midi_path = sys.argv[1]
    out_dir = sys.argv[2]

    mid = mido.MidiFile(midi_path)
    tpb = mid.ticks_per_beat

    chosen_idx = pick_top_note_tracks(mid, top_n=4)
    if not chosen_idx:
        print("Nessuna traccia con note trovata.")
        sys.exit(2)

    print(f"ticks_per_beat = {tpb}")
    print(f"Tracce scelte (top 4 per numero note_on): {chosen_idx}")

    for k, tr_idx in enumerate(chosen_idx, start=1):
        tr = mid.tracks[tr_idx]
        intervals = extract_intervals(tr)
        mono = reduce_to_monophonic_highest(intervals)

        out_path = os.path.join(out_dir, f"track{k}.asm")
        label = f"Music_Custom_Track{k}"
        write_pokeyellow_asm(mono, tpb, out_path, label)
        print(f"OK: {out_path}  (intervals: {len(intervals)} -> mono: {len(mono)})")

    print("Fatto.")


if __name__ == "__main__":
    main()