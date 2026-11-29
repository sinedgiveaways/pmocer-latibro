"""One text report on nn::vi::ListFrameHistory and the code that calls it, from the game's ExeFS.

Why: the frame-21 stall is a wait for ListFrameHistory entries (the game asks "how many" with out=0 count=0, then calls
again with count=1 and a buffer, main+0x1540460 and main+0x15404c0). Orbitals answers 0 and stores nothing because the
layout of nn::vi::FrameInfo is unknown. This report holds what is needed to read it: the symbols, the game's code after
the second call (which offsets of the buffer it reads) and the SDK's own ListFrameHistory (which offsets it writes). It is
built as a Windows executable by .github/workflows/frame-report.yml so it runs without git, uv or Python.

Usage: orbitals-frame-report.exe [EXEFS_DIR] [--out frame_report.txt] [--sym TEXT ...]
       uv run tools/analisis/frame_report.py [EXEFS_DIR] [--out frame_report.txt] [--sym TEXT ...]
--sym TEXT lists only the symbols whose name contains TEXT (full mangled names, every module, imports too):
no disassembly. Used to find the exact name of an SDK function to replace.
--func TEXT disassembles every function whose symbol name contains TEXT (the first FUNCTION_CAP instructions of each),
with calls named: how an SDK function reads and writes the objects it is given, before a host override replaces it.
--resolution: where Orbitals chooses its TV output size (1920x1080): the SDK's display-resolution and mode functions
and every call to them from the game, and the game's functions that reference resolution text ("ResX", "r.SetRes",
"1920x1080"...) in UTF-8 or UTF-16 (Unreal's TCHAR), each with its callers, callees and code. For the native 1440p and
4K output (28/11/2026; the idea from OrbitalsPCRecomp's TV resolution, AGPL-3.0: no code taken).
--miss LOG: for a "rt_dispatch: no function at guest pc X ... (lr Y)" in the log, the raw words and code around X
(is it after padding, a ret, a branch?) and around the call at Y, with the function that holds each: what the generator's
function discovery (recomp/gen.py discover) missed. A double-click runs it when the log has such a line.
--stack LOG names the game frames of the abort's thread dump in an orbitals.log (q.py fn for each: callers, named
callees, strings, and the code before the call, where its arguments are set), for the threads named like --thread
(default STACK_THREADS): Unreal's "GameThread timed out waiting for RenderThread" stops in game code the sandbox cannot
name without the ExeFS (logs81, 27/11/2026). Double-clicked next to exefs/: with a logs/orbitals.log holding an abort's
thread dump it does that, otherwise it writes the --resolution report.
EXEFS_DIR holds main, sdk and subsdk0 (default: ORBITALS_GAME/exefs, ./exefs, or exefs next to the executable).
Builds the binary database in a temporary folder (about a minute), then writes the report. Nothing of the game is kept.
"""

import argparse
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

try:  # from the source tree; the frozen executable carries these modules itself
    _root = Path(__file__).resolve().parents[2]
    for _p in (_root / "recomp", _root / "tools/gpu", _root / "tools/analisis"):
        sys.path.insert(0, str(_p))
except IndexError:
    pass

import bindb  # noqa: E402
from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs  # noqa: E402
from nso import Nso  # noqa: E402

CALLER_SITES = ("main+0x1540460", "main+0x15404c0")
CODE_WINDOW = ("main", 0x1540400, 0x1540700)  # module, start, end: around the Viewport thread's wait and both calls
FUNCTION_CAP = 160  # instructions printed for a whole function
NAMES = ("ListFrameHistory", "GetLatestFrameNumber")
# --stack: the threads of Unreal's "GameThread timed out waiting for RenderThread" (logs75, logs78, logs81)
# --resolution: the SDK functions that answer the display size or mode, and the text the game's resolution code uses
RES_SYMBOLS = ("DisplayResolution", "GetDisplayMode", "DisplayModeInfo", "GraphicsScale", "GetOperationMode",
               "GetDefaultDisplay", "ListDisplayModes", "GetDisplayResolution", "SetDisplayMode", "GetDisplayLogicalResolution")
RES_TEXT = ("ResX", "ResY", "r.SetRes", "SetRes", "1920x1080", "1920", "%dx%d", "%ix%i", "ScreenPercentage",
            "GameViewport", "Resolution", "r.MobileContentScaleFactor", "DisplayResolution")
RES_FUNCS = 24   # referencing functions summarized per text, at most
# The second look (28/11/2026, build d6efcc0a51c1c792): -ResX/-ResY on the host command line changed nothing on screen,
# so the code that chooses the size: the r.SetRes handler and the parser it calls, and the graphics scale the game
# keeps at [object + 0x1168] (main+0x534da0 on notification 0x12c, main+0x534fe0 at start) and every function that
# reads that field.
RES_AT = (0x35D2360, 0x34CAB70, 0x534DA0, 0x534FE0)
RES_FIELD = 0x1168
# The third look (28/11/2026): main+0x53485c indexes a float table with the graphics scale and sets a console variable
# with the product (main+0x534888: a number to text, then the variable's Set): the table and the texts it uses, the
# pair of numbers main+0x534ab0 returns, and the r.SetRes parser main+0x35d2360 (inside a larger detected function)
RES_FLOATS = (0x77C9F2C, 40)          # address, count
RES_TEXTS = (0x73210C6, 0x73EF6A0, 0x73EF6D2, 0x75C3ABE, 0x7457000, 0x75C3000)
RES_RANGES = ((0x534AB0, 0x534C40), (0x35D2360, 0x35D2900), (0x534600, 0x534AB0))
RES_CAP = 420
STACK_THREADS = ("RenderThread", "GameThread", "RHIThread", "RHIInterruptThread", "Foreground Worker")


def demangle_or_same(names: list[str]) -> dict[str, str]:
    """bindb's c++filt is not on Windows: keep the mangled names there (they still contain the readable words)."""
    try:
        res = subprocess.run(["c++filt"], input="\n".join(names), capture_output=True, text=True, check=True)
        return dict(zip(names, res.stdout.split("\n"), strict=False))
    except OSError, subprocess.CalledProcessError:
        return {n: n for n in names}


bindb.demangle = demangle_or_same


def find_exefs(arg: str | None) -> Path:
    cands = []
    if arg:
        cands.append(Path(arg))
    if os.environ.get("ORBITALS_GAME"):
        cands.append(Path(os.environ["ORBITALS_GAME"]) / "exefs")
    cands += [Path("exefs"), Path(sys.argv[0]).resolve().parent / "exefs"]
    for c in cands:
        if (c / "main").exists():
            return c
    sys.exit(
        "ExeFS not found (needs a folder with main, sdk and subsdk0). Pass it: orbitals-frame-report.exe C:\\path\\exefs"
    )


class Report:
    def __init__(self, db: sqlite3.Connection, exefs: Path) -> None:
        self.db = db
        self.exefs = exefs
        # real sizes: main is large enough that sdk starts within main's first 256 MiB (a fixed span named sdk code main+...)
        self.spans = db.execute("SELECT name, base, size FROM module ORDER BY base").fetchall()
        self.base = {m: b for m, b, _ in self.spans}
        self.names: dict[int, str] = {}
        for addr, name in db.execute("SELECT addr, name FROM plt WHERE name IS NOT NULL"):
            self.names[addr] = name
        for addr, name in db.execute("SELECT addr, name FROM func WHERE name IS NOT NULL AND name != ''"):
            self.names.setdefault(addr, name)
        self.images: dict[str, bytes] = {}
        self.md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        self.lines: list[str] = []

    def out(self, text: str = "") -> None:
        print(text)
        self.lines.append(text)

    def rel(self, addr: int) -> str:
        for mod, base, size in self.spans:
            if base <= addr < base + size:
                return f"{mod}+{addr - base:#x}"
        return f"{addr:#x}"

    def image(self, mod: str) -> bytes:
        if mod not in self.images:
            self.images[mod] = bytes(Nso(str(self.exefs / mod)).image)
        return self.images[mod]

    def module_of(self, addr: int) -> str:
        return next(m for m, base, size in self.spans if base <= addr < base + size)

    def disasm(self, lo: int, hi: int, cap: int | None = None) -> None:
        mod = self.module_of(lo)
        base = self.base[mod]
        rows = list(self.md.disasm(self.image(mod)[lo - base : hi - base], lo))
        if cap and len(rows) > cap:
            self.out(f"  (function has {len(rows)} instructions, first {cap} shown)")
            rows = rows[:cap]
        for i in rows:
            note = ""
            if i.mnemonic in ("bl", "b") and i.op_str.startswith("#"):
                t = int(i.op_str[1:], 16)
                note = f"  ; {self.rel(t)} {self.names.get(t, '')}"
            self.out(f"  {self.rel(i.address):>16}  {i.mnemonic:8} {i.op_str}{note}")

    def function_at(self, addr: int) -> tuple[int, int, str | None] | None:
        return self.db.execute(
            "SELECT addr, end, name FROM func WHERE addr<=? AND end>? ORDER BY addr DESC LIMIT 1", (addr, addr)
        ).fetchone()

    def symbols(self, patterns: list[str]) -> None:
        for pat in patterns:
            self.out(f"== Symbols containing {pat!r} (module, address, kind, name)")
            rows = self.db.execute(
                "SELECT module, addr, kind, name FROM sym WHERE name LIKE ? ORDER BY name, module", (f"%{pat}%",)
            ).fetchall()
            for mod, addr, kind, name in rows:
                where = self.rel(addr) if addr is not None else "(import)"
                self.out(f"  {mod:8} {where:20} {kind:7} {name}")
            if not rows:
                self.out("  (none)")
            self.out()

    def functions(self, patterns: list[str]) -> None:
        seen = set()
        for pat in patterns:
            rows = self.db.execute(
                "SELECT addr, name FROM sym WHERE kind='func' AND addr IS NOT NULL AND name LIKE ? ORDER BY addr",
                (f"%{pat}%",),
            ).fetchall()
            if not rows:
                self.out(f"== No function contains {pat!r}\n")
            for addr, name in rows:
                f = self.function_at(addr)
                if not f or f[0] in seen:
                    continue
                seen.add(f[0])
                self.out(f"== {name} at {self.rel(f[0])} ({(f[1] - f[0]) // 4} instructions)")
                self.disasm(f[0], f[1], FUNCTION_CAP)
                self.out()

    def name_of(self, addr: int) -> str:
        n = self.names.get(addr)
        if n:
            return n
        row = self.db.execute("SELECT name FROM sym WHERE addr=? AND kind='func' LIMIT 1", (addr,)).fetchone()
        return row[0] if row and row[0] else ""

    def summary(self, addr: int, limit: int = 10) -> None:
        """q.py fn for the function containing addr: callers, named callees first, strings."""
        f = self.function_at(addr)
        if not f:
            self.out(f"    {self.rel(addr)}: no function found")
            return
        start, end, _ = f
        ncallers = self.db.execute(
            "SELECT count(DISTINCT caller) FROM call WHERE target=? OR target IN (SELECT addr FROM plt WHERE target=?)",
            (start, start),
        ).fetchone()[0]
        out = self.db.execute(
            "SELECT target, count(*) FROM call WHERE site>=? AND site<? AND NOT (target>=? AND target<?) "
            "GROUP BY target ORDER BY count(*) DESC",
            (start, end, start, end),
        ).fetchall()
        self.out(
            f"    in {self.rel(start)} {self.name_of(start)} ({(end - start) // 4} instructions, {ncallers} callers, "
            f"{len(out)} callees)"
        )
        named = sorted(out, key=lambda t: not self.name_of(t[0]))
        for t, n in named[:limit]:
            self.out(f"      -> {self.rel(t)} {self.name_of(t)}" + (f" x{n}" if n > 1 else ""))
        strs = self.db.execute(
            "SELECT DISTINCT s.text FROM ref r JOIN str s ON s.addr=r.target WHERE r.site>=? AND r.site<?", (start, end)
        ).fetchall()
        for (s,) in strs[:limit]:
            self.out(f'      "{s[:120]}"')

    def rodata_hits(self, text: str) -> list[int]:
        """Addresses where text starts as a whole string (after a NUL) in any module's image, UTF-8 or UTF-16LE."""
        hits = []
        for mod, base, _ in self.spans:
            img = self.image(mod)
            for enc, nul in ((text.encode(), b"\0"), (text.encode("utf-16le"), b"\0\0")):
                i = img.find(enc)
                while i >= 0 and len(hits) < 400:
                    j = i
                    if enc[1:2] == b"\0":   # UTF-16: back to the start of the string, 2 bytes at a time
                        while j >= 2 and img[j - 2 : j] != nul and img[j - 1] < 0x80 and img[j - 2] >= 0x20:
                            j -= 2
                    else:
                        while j >= 1 and img[j - 1] != 0 and 0x20 <= img[j - 1] < 0x7F:
                            j -= 1
                    hits.append(base + j)
                    i = img.find(enc, i + 1)
        return sorted(set(hits))

    def resolution(self) -> None:
        """Where the game chooses its 1920x1080 TV output: the SDK's answers and the game's resolution text."""
        self.out("== SDK functions about the display size or mode (module, address, kind, name)")
        plts = []
        for pat in RES_SYMBOLS:
            for mod, addr, kind, name in self.db.execute(
                "SELECT module, addr, kind, name FROM sym WHERE name LIKE ? ORDER BY module", (f"%{pat}%",)
            ):
                self.out(f"  {mod:8} {self.rel(addr) if addr is not None else '(import)':20} {kind:7} {name}")
            plts += self.db.execute("SELECT addr, module, name FROM plt WHERE name LIKE ?", (f"%{pat}%",)).fetchall()
        self.out("\n== The game's calls to them")
        for addr, mod, name in sorted(set(plts)):
            sites = self.db.execute("SELECT site FROM call WHERE target=? ORDER BY site LIMIT 12", (addr,)).fetchall()
            self.out(f"-- {name} (stub {self.rel(addr)}): {len(sites)} call sites")
            for (site,) in sites:
                self.out(f"  call at {self.rel(site)}")
                self.summary(site)
                self.out("    code around the call:")
                f = self.function_at(site)
                self.disasm(max(site - 4 * 12, f[0] if f else site - 48), site + 4 * 8)
        self.out()
        seen: set[int] = set()
        for text in RES_TEXT:
            hits = self.rodata_hits(text)
            self.out(f"== Text {text!r}: {len(hits)} strings")
            funcs = []
            for h in hits:
                rows = self.db.execute("SELECT DISTINCT func FROM ref WHERE target=?", (h,)).fetchall()
                if not rows:
                    continue
                mod = self.module_of(h)
                raw = self.image(mod)[h - self.base[mod] : h - self.base[mod] + 96]
                shown = raw.decode("utf-16le", "replace").split("\0")[0] if raw[1:2] == b"\0" else raw.split(b"\0")[0].decode("latin-1")
                self.out(f'  {self.rel(h)} "{shown[:80]}": referenced by {len(rows)} functions')
                funcs += [r[0] for r in rows]
            for fn in funcs[:RES_FUNCS]:
                if fn in seen:
                    continue
                seen.add(fn)
                self.summary(fn)
                callers = self.db.execute("SELECT DISTINCT caller FROM call WHERE target=? LIMIT 6", (fn,)).fetchall()
                self.out("      called from: " + (", ".join(self.rel(c[0]) for c in callers) or "(no direct caller)"))
            self.out()
        main = self.base["main"]
        img = self.image("main")
        at, n = RES_FLOATS
        import struct

        vals = struct.unpack_from(f"<{n}f", img, at)
        self.out(f"== Floats at main+{at:#x} (indexed by the graphics scale): " + ", ".join(f"[{i}]={v:g}" for i, v in enumerate(vals)))
        for t in RES_TEXTS:
            raw = img[t : t + 160]
            u16 = raw.decode("utf-16le", "replace").split("\0")[0]
            u8 = raw.split(b"\0")[0].decode("latin-1")
            self.out(f'== Text at main+{t:#x}: utf-16 "{u16[:70]}" / utf-8 "{u8[:70]}"')
        for lo, hi in RES_RANGES:
            self.out(f"== Code main+{lo:#x}..{hi:#x}")
            self.disasm(main + lo, main + hi)
        self.out()
        self.out("== The functions that choose the size (this build), whole, with their callers")
        for off in RES_AT:
            self.whole(self.base["main"] + off)
        self.out(f"== Functions that load or store a 32-bit field at +{RES_FIELD:#x} (the graphics scale)")
        for fn in self.field_users(RES_FIELD)[:16]:
            self.whole(fn)
        for fn in sorted(seen)[:12]:
            f = self.function_at(fn)
            if f:
                self.out(f"== Code of {self.rel(f[0])} {self.name_of(f[0])}")
                self.disasm(f[0], f[1], FUNCTION_CAP)
                self.out()

    def whole(self, addr: int) -> None:
        f = self.function_at(addr)
        if not f:
            self.out(f"-- {self.rel(addr)}: no function found\n")
            return
        self.out(f"-- {self.rel(f[0])} {self.name_of(f[0])}")
        self.summary(f[0])
        callers = self.db.execute("SELECT DISTINCT caller FROM call WHERE target=? LIMIT 8", (f[0],)).fetchall()
        self.out("      called from: " + (", ".join(self.rel(c[0]) for c in callers) or "(no direct caller)"))
        self.disasm(f[0], f[1], RES_CAP)
        self.out()

    def field_users(self, off: int) -> list[int]:
        """Functions of main with LDR/STR Wt, [Xn, #off] (32-bit, unsigned offset): a raw word search, no disassembly."""
        import numpy as np

        mod, base = "main", self.base["main"]
        lo, hi = self.db.execute("SELECT text_lo, text_hi FROM module WHERE name=?", (mod,)).fetchone()
        img = self.image(mod)
        words = np.frombuffer(img[lo - base : hi - base], dtype="<u4")   # text_lo/hi are absolute
        imm = (off // 4) << 10
        hits = np.nonzero(((words & 0xFFFFFC00) == (0xB9400000 | imm)) | ((words & 0xFFFFFC00) == (0xB9000000 | imm)))[0]
        funcs = []
        for i in hits.tolist():
            f = self.function_at(lo + 4 * i)
            if f and f[0] not in funcs:
                funcs.append(f[0])
        return funcs

    def miss(self, log: Path) -> None:
        pat = re.compile(r"no function at guest pc 0x[0-9a-f]+ \((main|sdk|subsdk0)\+(0x[0-9a-f]+)\).*?\(lr 0x[0-9a-f]+ \((main|sdk|subsdk0)\+(0x[0-9a-f]+)\)")
        seen = set()
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            m = pat.search(line)
            if not m or (m[1], m[2]) in seen:
                continue
            seen.add((m[1], m[2]))
            pc = self.base[m[1]] + int(m[2], 16)
            lr = self.base[m[3]] + int(m[4], 16)
            self.out(f"== Missed start {self.rel(pc)}, called from {self.rel(lr - 4)}")
            img, b = self.image(m[1]), self.base[m[1]]
            words = [int.from_bytes(img[pc - b + 4 * k : pc - b + 4 * k + 4], "little") for k in range(-8, 8)]
            self.out("  words -8..+7: " + " ".join(f"{w:08x}" for w in words))
            f = self.function_at(pc)
            self.out(f"  detected function holding it: {self.rel(f[0])}..{self.rel(f[1])}" if f else "  in no detected function")
            refs = self.db.execute("SELECT site, kind FROM ref WHERE target=? LIMIT 12", (pc,)).fetchall()
            self.out("  materialised by: " + (", ".join(f"{self.rel(r[0])} ({r[1]})" for r in refs) or "nothing"))
            slots = self.db.execute("SELECT slot FROM fptr WHERE target=? LIMIT 12", (pc,)).fetchall()
            self.out("  data slots pointing to it: " + (", ".join(self.rel(r[0]) for r in slots) or "none"))
            calls = self.db.execute("SELECT site, kind FROM call WHERE target=? LIMIT 12", (pc,)).fetchall()
            self.out("  branches to it: " + (", ".join(f"{self.rel(c[0])} ({c[1]})" for c in calls) or "none"))
            self.out("  code around it:")
            self.disasm(pc - 4 * 24, pc + 4 * 48)
            self.out(f"  the call site {self.rel(lr - 4)}:")
            self.summary(lr)
            fl = self.function_at(lr)
            self.disasm(max(lr - 4 * 40, fl[0] if fl else lr - 160), lr + 4 * 8)
            self.out()
        if not seen:
            self.out(f"== No 'no function at guest pc' line in {log}")

    def stack(self, log: Path, threads: list[str]) -> None:
        """The game frames of the abort's thread dump: what each one is, and the code before each call."""
        head = re.compile(r'^\s*thread (0x[0-9a-f]+) "([^"]*)"')
        frame = re.compile(r"^\s*(?:guest )?frame\s+\d+:\s*(main|sdk|subsdk0)\+(0x[0-9a-f]+)")
        stacks: list[tuple[str, list[tuple[str, int]]]] = []
        cur = None
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            m = head.match(line)
            if m:
                cur = None
                if any(t.lower() in m[2].lower() for t in threads):
                    cur = (f"{m[1]} {m[2]}", [])
                    stacks.append(cur)
                continue
            m = frame.match(line)
            if m and cur is not None:
                cur[1].append((m[1], int(m[2], 16)))
        if not stacks:
            self.out(f"== No thread named like {threads} in {log}")
            return
        seen: set[int] = set()
        for title, frames in stacks:
            self.out(f"== {title}: {len(frames)} frames")
            for mod, off in frames:
                if mod not in self.base:
                    continue
                addr = self.base[mod] + off
                self.out(f"  {mod}+{off:#x}")
                if addr in seen:
                    self.out("    (above)")
                    continue
                seen.add(addr)
                self.summary(addr)
                # the frame is a return address: the call is the instruction before it, its arguments just above
                self.out("    code before the call:")
                self.disasm(
                    max(addr - 4 * 16, self.function_at(addr)[0] if self.function_at(addr) else addr - 64), addr + 4
                )
            self.out()

    def run(self) -> None:
        self.out("== Symbols (module, address, kind, name)")
        wanted = []
        for pat in NAMES:
            for mod, addr, kind, name in self.db.execute(
                "SELECT module, addr, kind, name FROM sym WHERE name LIKE ? ORDER BY module", (f"%{pat}%",)
            ):
                where = self.rel(addr) if addr is not None else "(import)"
                self.out(f"  {mod:8} {where:20} {kind:7} {name}")
                if addr is not None and kind == "func":
                    wanted.append((pat, addr, name))

        self.out("\n== The functions that contain the two ListFrameHistory calls")
        for site in CALLER_SITES:
            mod, off = site.split("+")
            addr = self.base[mod] + int(off, 16)
            f = self.function_at(addr)
            if not f:
                self.out(f"  {site}: no function found")
                continue
            callers = self.db.execute("SELECT caller FROM call WHERE target=? LIMIT 8", (f[0],)).fetchall()
            self.out(f"  {site}: function {self.rel(f[0])}..{self.rel(f[1])} ({(f[1] - f[0]) // 4} instructions)")
            self.out("     called from: " + (", ".join(self.rel(c[0]) for c in callers) or "(no direct caller)"))

        mod, lo, hi = CODE_WINDOW
        self.out(f"\n== The game's code {mod}+{lo:#x}..{hi:#x} (both calls, the wait at +0x1540434, what follows)")
        self.disasm(self.base[mod] + lo, self.base[mod] + hi)

        for pat, addr, name in wanted:
            f = self.function_at(addr)
            if not f:
                continue
            self.out(f"\n== The SDK's own {pat}: {name} at {self.rel(f[0])} ({(f[1] - f[0]) // 4} instructions)")
            self.disasm(f[0], f[1], FUNCTION_CAP)
        if not wanted:
            self.out("\n(no ListFrameHistory/GetLatestFrameNumber function symbol with an address: only imports)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("exefs", nargs="?")
    ap.add_argument("--out", type=Path, default=Path("frame_report.txt"))
    ap.add_argument("--sym", action="append", default=[], help="list the symbols whose name contains this text")
    ap.add_argument(
        "--func", action="append", default=[], help="disassemble the functions whose name contains this text"
    )
    ap.add_argument("--resolution", action="store_true", help="where the game chooses its TV output size")
    ap.add_argument("--miss", type=Path, help="an orbitals.log that stopped on 'no function at guest pc'")
    ap.add_argument("--stack", type=Path, help="an orbitals.log with an abort's thread dump: name its game frames")
    ap.add_argument(
        "--thread",
        action="append",
        default=[],
        help="with --stack, the threads whose name contains this text (default: " + ", ".join(STACK_THREADS) + ")",
    )
    args = ap.parse_args()
    if len(sys.argv) == 1 and getattr(sys, "frozen", False):
        # double-clicked: an orbitals.log next to the executable or in logs\ is named, else the old report
        for c in (
            Path("orbitals.log"),
            Path("logs/orbitals.log"),
            Path(sys.argv[0]).resolve().parent / "logs/orbitals.log",
        ):
            # an abort's thread dump in it: name its frames; otherwise (a normal run) the resolution report, the
            # current question (28/11/2026: a double-click on a log without a dump gave an empty report)
            if c.exists():
                if "no function at guest pc" in c.read_text(encoding="utf-8", errors="replace"):
                    args.miss = c
                elif re.search(r'^\s*thread 0x[0-9a-f]+ "', c.read_text(encoding="utf-8", errors="replace"), re.M):
                    args.stack = c
                break
        if not args.stack and not args.miss:
            args.resolution = True
    exefs = find_exefs(args.exefs)
    print(f"ExeFS: {exefs.resolve()}\nBuilding the binary database (about a minute)...")
    # The database file stays open under Windows until the process ends, so the temporary folder cannot always be removed.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        dbpath = Path(tmp) / "bindb.sqlite"
        bindb.build(exefs, dbpath)
        db = sqlite3.connect(dbpath)
        rep = Report(db, exefs)
        print("\n----- report -----")
        if args.sym:
            rep.symbols(args.sym)
        if args.func:
            rep.functions(args.func)
        if args.stack:
            rep.stack(args.stack, args.thread or list(STACK_THREADS))
        if args.miss:
            rep.miss(args.miss)
        if args.resolution:
            rep.resolution()
        if not args.sym and not args.func and not args.stack and not args.resolution and not args.miss:
            rep.run()
        args.out.write_text("\n".join(rep.lines) + "\n", encoding="utf-8")
        db.close()
    print(f"\nReport written to {args.out.resolve()} ({len(rep.lines)} lines)")


if __name__ == "__main__":
    try:
        main()
    finally:
        if len(sys.argv) == 1 and getattr(sys, "frozen", False):
            input("Press Enter to close")
