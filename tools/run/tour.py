# /// script
# requires-python = ">=3.11"
# ///
"""A tour of the game's checkpoints: each one written into the save, reached through the title screen and Continue,
then a screenshot and the frame rate there; an HTML page of every stop at the end.

Why: testing place by place, by eye, takes too long (owner, 30/11/2026). The game runs with ORBITALS_CTL; this script
sends the control pipe's commands (core/base/ctl.c): `checkpoint NAME`, the button presses that take the game from play
to the title screen and Continue (a sequence file), `fps` and `screen PATH`. The checkpoints come from checkpoints.txt
(iostore.py checkpoints writes it on the player's machine; the names are the game's and stay there).

Sequence file: one press per line, "[p2 ]<ticks> <button> [hold]" as ctl.c's `press` takes it (60 Hz ticks after the
previous line; "p2" for player 2's pad, which Orbitals' title screen waits for too; buttons A B X Y L R ZL ZR PLUS MINUS LEFT UP RIGHT DOWN, sticks "LSTICK x y"); "wait <seconds>" lines
pause. Make it from a recording (ORBITALS_INPUT_RECORD, the menu's Diagnostics row) of going to the title screen and
choosing Continue once.

Usage (Windows, from the game folder, the game running with "ctl = orbitals" in orbitals.ini):
  setup\\python\\python.exe tour.py --sequence tour-sequence-orbitals.txt [--only TEXT] [--settle 20] [--measure 10]
The pictures and tour.html go to tour\\ beside it; the log holds the "ctl: fps" and "ctl: checkpoint" lines.
"""

import argparse
import html
import re
import sys
import time
from pathlib import Path

PIPE = r"\\.\pipe\orbitals"


def send(line: str, pipe: str) -> None:
    for _ in range(50):  # the game reads one command per connection; it may be busy for a moment
        try:
            with open(pipe, "w", encoding="utf-8") as f:
                f.write(line + "\n")
            return
        except OSError:
            time.sleep(0.1)
    raise SystemExit(f"tour: cannot write to {pipe}: is the game running with ctl = orbitals?")


def checkpoints(path: Path) -> list[str]:
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
    out = []
    for line in text.splitlines():
        if line.startswith("checkpoint\t"):
            out.append(line.split("\t")[1].strip())
        elif line.strip() and "\t" not in line:
            out.append(line.strip())
    return out


def play(sequence: list[str], pipe: str) -> None:
    for line in sequence:
        m = re.match(r"wait\s+([\d.]+)", line)
        if m:
            time.sleep(float(m.group(1)))
            continue
        parts = line.split()
        ticks = int(parts[1] if parts[0] in ("p1", "p2") else parts[0])  # "p2 <ticks> ...": player 2's pad
        send(f"press {line}", pipe)
        time.sleep(ticks / 60 + 0.05)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--checkpoints", type=Path, default=Path("checkpoints.txt"))
    ap.add_argument("--sequence", type=Path, required=True, help="presses from play to the title screen and Continue")
    ap.add_argument("--only", help="only the checkpoints whose name holds this text")
    ap.add_argument("--settle", type=float, default=45, help="seconds after Continue before measuring (loading)")
    ap.add_argument("--measure", type=float, default=10, help="seconds the frame rate is measured over")
    ap.add_argument("--start", type=int, default=0, help="the first stop's number (as the pictures are numbered)")
    ap.add_argument("--dev", action="store_true", help="also the DEV_ / DEBUG checkpoints (left out by default)")
    ap.add_argument("--out", type=Path, default=Path("tour"))
    ap.add_argument("--pipe", default=PIPE)
    a = ap.parse_args()
    names = [n for n in checkpoints(a.checkpoints) if not a.only or a.only.lower() in n.lower()]
    if not a.dev:  # the studio's own test checkpoints (DEV_..., DEV - ..., DEBUG - ...): not part of the game's path
        names = [n for n in names if not re.match(r"(?i)(dev|debug)\b|(dev|debug)_", n)]
    names = names[a.start :]  # resume after a stop that left the game in the menus
    seq = [
        s.strip() for s in a.sequence.read_text(encoding="utf-8").splitlines() if s.strip() and not s.startswith("#")
    ]
    if not names or not seq:
        print("tour: no checkpoints or an empty sequence", file=sys.stderr)
        return 1
    a.out.mkdir(exist_ok=True)
    rows = []
    for k, name in enumerate(names, a.start):
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name)[:60]
        shot = (a.out / f"{k:03d}_{safe}.png").absolute()
        print(f"[{k + 1}/{len(names)}] {name}", flush=True)
        send(f"checkpoint {name}", a.pipe)
        play(seq, a.pipe)
        time.sleep(a.settle)
        send("fps", a.pipe)  # starts the window
        time.sleep(a.measure)
        send("fps", a.pipe)  # its mean: "ctl: fps" in the log
        send(f"screen {shot}", a.pipe)
        time.sleep(1.5)
        rows.append((k, name, shot.name))
    page = ["<!doctype html><meta charset=utf-8><title>Orbitals tour</title>",
            "<style>body{background:#111;color:#ddd;font:14px sans-serif}figure{display:inline-block;margin:6px}"
            "img{width:480px}</style>",
            "<p>Frame rates: the log's <code>ctl: fps</code> lines, in this order.</p>"]  # fmt: skip
    for k, name, file in rows:
        page.append(
            f"<figure><img src='{html.escape(file)}'><figcaption>{k:03d} {html.escape(name)}</figcaption></figure>"
        )
    (a.out / "tour.html").write_text("\n".join(page), encoding="utf-8")
    print(f"tour: {len(rows)} stops, {a.out / 'tour.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
