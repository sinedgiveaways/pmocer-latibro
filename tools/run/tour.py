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
tour\\times.txt has the clock time of each stop's measure, and tour\\gpu.csv, when nvidia-smi is there (NVIDIA's driver
installs it), the GPU's clocks, load, power and temperature every second (--no-gpu-log leaves it out). Why: in the
owner's tour of 02/12/2026 the same scene (Second Arrival, CompleteColourAndMusic: 198 draws, 173 passes a frame) took
12.5 ms of GPU at the start and 30 ms at the end, every pass and compute program slower by the same factor; the GPU's
clock is the first thing to rule out.
"""

import argparse
import html
import re
import shutil
import subprocess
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


def log_size(log: Path) -> int:
    try:
        return log.stat().st_size
    except OSError:
        return -1


def applied_since(log: Path, offset: int) -> int:
    """The "input: script frame" lines (one per press the game applied, input_script.c) after byte offset."""
    try:
        with open(log, "rb") as f:
            f.seek(offset)
            return f.read().count(b"input: script frame")
    except OSError:
        return 0


PERF = re.compile(
    rb"perf: frame (\d+): interval avg [\d.]+ ms max ([\d.]+) ms.*?textures uploaded (\d+) .*?shaders: (\d+) loaded"
)
HITCH_MS = 1000.0  # the level load's one long frame
LOAD_UPLOADS = 60  # or this many textures uploaded in one perf line: the load at 30 fps, with no frame that long
MAX_ROUNDS = 40  # the last round again up to this many while no load shows


def perf_since(log: Path, offset: int) -> list[tuple[int, float, int, int]]:
    """The perf lines after byte offset: (frame, longest frame in ms, textures uploaded, shaders loaded)."""
    try:
        with open(log, "rb") as f:
            f.seek(offset)
            data = f.read()
    except OSError:
        return []
    return [(int(m[1]), float(m[2]), int(m[3]), int(m[4])) for m in PERF.finditer(data)]


def load_seen(log: Path, offset: int) -> bool:
    """A frame of a second or more since offset: the level load after the character choice. In the 60 fps tour of
    01/12/2026 (orbitals-lab run 46733455709, 20 stops) every stop had exactly one after the first character-choice
    round, 2.5 s after it (1.1-1.5 s long); in the menus before it, one stop of 20 had one too (1.8 s at the title
    screen), hence counting only from the first round on."""
    return any(is_load(p) for p in perf_since(log, offset))


def is_load(p: tuple[int, float, int, int]) -> bool:
    """At 30 fps with the submit catchup (orbitals-lab run 46768991764) the load had no 1 s frame but 89 and 133
    textures uploaded in one perf line; the menus before the first round had 42 at most (run 46733455709)."""
    return p[1] >= HITCH_MS or p[2] >= LOAD_UPLOADS


def play(sequence: list[str], pipe: str, log: Path) -> int:
    """Every press of a group (the lines up to a "wait") is sent at once, at its sum of ticks from now.

    The ticks are game time (two per present at 30 fps, runtime/core/boot/game.c): at 9 fps 60 ticks take 3.3 s.
    Sleeping ticks/60 seconds between presses, as before, sent each one too early there, so its "ticks from now"
    landed before the previous press: the pause menu got DOWN, A and A out of order and the tour ended on the
    character choice after every stop under 13 fps (owner's tour of 02/12/2026, AsteroidFields). Queued together, the
    game applies them in order at any frame rate; the log's "input: script" lines say when the last one is done.

    "rounds-until-load N" (a line of the sequence): the lines after it are rounds of N presses, each sent and applied
    before the next, and the rounds stop once the level load shows in the log (load_seen). The character choice's
    rounds went on ~20 s after the level had loaded, sent all at once (run 46733455709: jumps and walks in play).

    Returns the log offset from which the level load is looked for (-1 without rounds or without a log).
    """
    groups: list[list[str]] = [[]]
    waits: list[float] = []
    rounds, per_round = [], 0
    for i, line in enumerate(sequence):
        m = re.match(r"wait\s+([\d.]+)", line)
        r = re.match(r"rounds-until-load\s+(\d+)", line)
        if r:
            per_round = int(r.group(1))
            rest = [s for s in sequence[i + 1 :] if not s.startswith("wait")]
            rounds = [rest[j : j + per_round] for j in range(0, len(rest), per_round)]
            break
        if m:
            waits.append(float(m.group(1)))
            groups.append([])
        else:
            groups[-1].append(line)

    def send_group(group: list[str]) -> None:
        start, total = log_size(log), 0
        for line in group:
            parts = line.split()
            who = parts[0] + " " if parts[0] in ("p1", "p2") else ""  # "p2 <ticks> ...": player 2's pad
            rest = parts[1:] if who else parts
            total += int(rest[0])
            send(f"press {who}{total} {' '.join(rest[1:])}", pipe)
        if group:
            wait_applied(log, start, len(group), total)

    for k, group in enumerate(groups):
        send_group(group)
        if k < len(waits):
            time.sleep(waits[k])
    if not rounds:
        return -1
    since = log_size(log)
    # The character choice came after the 14th round in the second pass at 30 fps (run 46768991764): the last round
    # again until the load shows, up to MAX_ROUNDS.
    rounds = rounds + [rounds[-1]] * max(0, MAX_ROUNDS - len(rounds))
    for n, group in enumerate(rounds, 1):
        send_group(group)
        if since >= 0 and load_seen(log, since):
            print(f"tour: level load seen after character-choice round {n} of {len(rounds)}", flush=True)
            return since
    print("tour: no level load seen during the character-choice rounds", file=sys.stderr)
    return since


def wait_ready(log: Path, since: int, most: float, after: float) -> None:
    """After the level load (load_seen from since): two perf lines in a row with no texture uploaded and the same
    shader count, then `after` seconds more; at most `most` seconds in all. In run 46733455709 that point came
    7-29 s after the load (median ~11 s), against a fixed 30 s after the last of the rounds, ~50 s after the load."""
    t0 = time.monotonic()
    if since < 0 or log_size(log) < 0:
        time.sleep(most)
        return
    while time.monotonic() - t0 < most:
        ps = perf_since(log, since)
        k = next((i for i, p in enumerate(ps) if is_load(p)), -1)
        if k >= 0:
            tail = ps[k + 1 :]
            for a, b in zip(tail, tail[1:], strict=False):
                if a[2] == 0 and b[2] == 0 and a[3] == b[3]:
                    left = most - (time.monotonic() - t0)
                    print(f"tour: level settled at frame {b[0]}", flush=True)
                    time.sleep(max(0.0, min(after, left)))
                    return
        time.sleep(1.0)
    print(f"tour: the level did not settle in {most:.0f} s; measuring anyway", file=sys.stderr)


def arrive(name: str, seq_load: list[str], seq_after: list[str], a: argparse.Namespace) -> None:
    """Checkpoint name, the way there, the level settled, then the after-load presses and --settle-after seconds.

    Waiting for the level before going on matters at the first stop too, played twice: its second pass, sent during
    the load, lost its pause press and never left the level (orbitals-lab run 46762579261: measured in the cutscene).
    """
    send(f"checkpoint {name}", a.pipe)
    since = play(seq_load, a.pipe, a.log)
    wait_ready(a.log, since, a.settle, 0.0)
    if seq_after:
        play(seq_after, a.pipe, a.log)
    time.sleep(a.settle_after)


def wait_applied(log: Path, start: int, count: int, ticks: int) -> None:
    if start < 0:  # no log to read: wait as at 30 fps, twice over
        time.sleep(ticks / 30 + 1)
        return
    limit = time.monotonic() + max(120.0, ticks / 6)  # 6 ticks a second: 3 fps
    while applied_since(log, start) < count:
        if time.monotonic() > limit:
            print(f"tour: only {applied_since(log, start)} of {count} presses applied; going on", file=sys.stderr)
            return
        time.sleep(0.5)
    time.sleep(0.5)  # the last press's hold


def start_gpu_log(path: Path) -> subprocess.Popen | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        print("tour: no nvidia-smi: no gpu.csv", file=sys.stderr)
        return None
    fields = "timestamp,pstate,clocks.gr,clocks.mem,utilization.gpu,power.draw,temperature.gpu"
    with open(path, "w", encoding="utf-8") as f:  # the child keeps its own handle
        return subprocess.Popen([exe, f"--query-gpu={fields}", "--format=csv", "-l", "1"], stdout=f)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--checkpoints", type=Path, default=Path("checkpoints.txt"))
    ap.add_argument("--sequence", type=Path, required=True, help="presses from play to the title screen and Continue")
    ap.add_argument("--only", help="only the checkpoints whose name holds this text")
    ap.add_argument("--settle", type=float, default=45, help="seconds after Continue before measuring (loading); with "
                    "a rounds-until-load sequence, the most to wait for the level to settle (wait_ready)")
    ap.add_argument("--settle-after", type=float, default=3, help="seconds more once the level has settled")
    ap.add_argument("--burst", type=int, default=0, help="screenshots right after the cutscene skip, before the "
                    "measure: <stop>_burst_NN.png (a defect on the characters for a few seconds after it, owner 01/12/2026)")
    ap.add_argument("--burst-every", type=float, default=0.5, help="seconds between the burst's screenshots")
    ap.add_argument("--measure", type=float, default=10, help="seconds the frame rate is measured over")
    ap.add_argument("--start", type=int, default=0, help="the first stop's number (as the pictures are numbered)")
    ap.add_argument("--order", default="", help="the stops to make and their order, as positions (1 = first) in the "
                    "checkpoint list once DEV and DEBUG are left out, comma-separated: the story's order with the "
                    "stops of no use left out (the owner, 02/12/2026), without naming the game's checkpoints in git")
    ap.add_argument("--count", type=int, default=0, help="at most this many stops (0: all): a tour in parts, each "
                    "under orbitals-lab's 120-minute job limit (about 100 s a stop before the waits on the log, 01/12/2026)")
    ap.add_argument("--dev", action="store_true", help="also the DEV_ / DEBUG checkpoints (left out by default)")
    ap.add_argument("--out", type=Path, default=Path("tour"))
    ap.add_argument("--pipe", default=PIPE)
    ap.add_argument("--log", type=Path, default=Path("logs/orbitals.log"), help="the game's log (presses applied)")
    ap.add_argument("--no-gpu-log", action="store_true", help="no tour\\gpu.csv from nvidia-smi")
    a = ap.parse_args()
    names = [n for n in checkpoints(a.checkpoints) if not a.only or a.only.lower() in n.lower()]
    if not a.dev:  # the studio's own test checkpoints (DEV_..., DEV - ..., DEBUG - ...): not part of the game's path
        names = [n for n in names if not re.match(r"(?i)(dev|debug)\b|(dev|debug)_", n)]
    if a.order:
        picked = [int(x) for x in a.order.replace(" ", "").split(",") if x]
        bad = [k for k in picked if not 1 <= k <= len(names)]
        if bad:
            print(f"tour: --order positions {bad} are outside the {len(names)} checkpoints", file=sys.stderr)
            return 1
        names = [names[k - 1] for k in picked]
    names = names[a.start :]  # resume after a stop that left the game in the menus
    if a.count > 0:
        names = names[: a.count]
    seq = [
        s.strip() for s in a.sequence.read_text(encoding="utf-8").splitlines() if s.strip() and not s.startswith("#")
    ]
    # "after-load": the presses after it go once the level has settled, both players holding B for 11 s to skip
    # the opening cutscene (the owner, 01/12/2026: "maintenir le bouton B environ 10 secondes"; cutscenes are not
    # tested). Before the level has loaded B backs out of the character choice, hence after the load only.
    cut = seq.index("after-load") if "after-load" in seq else len(seq)
    seq_load, seq_after = seq[:cut], seq[cut + 1 :]
    if not names or not seq_load:
        print("tour: no checkpoints or an empty sequence", file=sys.stderr)
        return 1
    if log_size(a.log) < 0:
        print(f"tour: no log at {a.log}: presses timed as at 30 fps (--log names it)", file=sys.stderr)
    a.out.mkdir(exist_ok=True)
    gpu = start_gpu_log(a.out / "gpu.csv") if not a.no_gpu_log else None
    times = open(a.out / "times.txt", "w", encoding="utf-8")  # noqa: SIM115 - written as the tour goes
    rows = []
    try:  # Ctrl+C (the owner stopping a tour) still stops nvidia-smi
        for k, name in enumerate(names, a.start):
            safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name)[:60]
            shot = (a.out / f"{k:03d}_{safe}.png").absolute()
            print(f"[{k + 1}/{len(names)}] {name}", flush=True)
            # Wait for the save to be mounted before writing the checkpoint: the game mounts it
            # after EnsureSaveData which runs only after the first present, so at frame 0 save_root
            # is still empty and the checkpoint write silently fails ("no AutoSave" in the log).
            # "host save storage:" appears once per run, right after mount.
            if k == a.start:
                offset = log_size(a.log)
                for _ in range(120):  # up to 60 s
                    if offset >= 0:
                        with open(a.log, encoding="utf-8", errors="replace") as f:
                            f.seek(offset)
                            if "host save storage:" in f.read():
                                break
                    time.sleep(0.5)
            arrive(name, seq_load, seq_after, a)
            # At the first stop the game has just started: it read its save at boot, and unless the checkpoint went
            # in while the save was mounted, Continue loaded the save as the previous run left it (orbitals-lab runs
            # 46682251977 and 46684140409, 02/12/2026: HoverBoardEnd instead of EnteredDMC; the first stop of each
            # tour part showed the previous run's place). From play, the sequence goes back through the title
            # screen, which reads the save again: once more with the checkpoint written now.
            if k == a.start:
                arrive(name, seq_load, seq_after, a)
            # Player 2 exists for the game only with a second gamepad (input.c input_player_mask): without one its
            # presses go nowhere and the tour stays on the character choice (orbitals-lab run 46648867018, 02/12/2026:
            # "no gamepad", Steam Input's two virtual pads absent). Stop there with the reason instead of waiting.
            if k == a.start and any(s.startswith("p2 ") for s in seq):
                if a.log.exists():
                    text = a.log.read_text(encoding="utf-8", errors="replace")
                    if "for player 2" not in text:
                        print("tour: no gamepad for player 2 (the log has no 'gamepad ... for player 2'): turn both "
                              "controllers on, with Steam running, and start again", file=sys.stderr)
                        return 2
            for j in range(a.burst):
                send(f"screen {(a.out / f'{k:03d}_{safe}_burst_{j:02d}.png').absolute()}", a.pipe)
                time.sleep(a.burst_every)
            send("fps", a.pipe)  # starts the window
            t0 = time.strftime("%H:%M:%S")
            time.sleep(a.measure)
            send("fps", a.pipe)  # its mean: "ctl: fps" in the log
            times.write(f"{k:03d}\t{t0}\t{time.strftime('%H:%M:%S')}\t{name}\n")
            times.flush()
            send(f"screen {shot}", a.pipe)
            time.sleep(1.5)
            rows.append((k, name, shot.name))
    finally:
        times.close()
        if gpu:
            gpu.terminate()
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
