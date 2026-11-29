"""Function discovery (recomp/gen.py discover) on made-up code: an ADR that passes a function's address is a start, an
ADR that anchors a jump table is not.

Why: the owner's 0.4.0 stopped on "no function at guest pc main+0x452f240" (29/11/2026). The code there is
`adr x4, F; ...; b tail` then padding, and F ends with a `br` 14 words after the ADR: the jump-table rule (an ADR with a
`br` in the next 16 words) dropped F. Words from that report, rearranged at made-up addresses.
"""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "recomp"))
from gen import discover  # noqa: E402

BASE = 0x7000000000
PACIBSP, RET, NOP, UDF = 0xD503237F, 0xD65F03C0, 0xD503201F, 0x00000000


def adr(rd: int, at: int, target: int) -> int:
    off = target - at
    return 0x10000000 | ((off & 3) << 29) | (((off >> 2) & 0x7FFFF) << 5) | rd


def b(at: int, target: int) -> int:
    return 0x14000000 | (((target - at) >> 2) & 0x3FFFFFF)


def module(words: list[int]) -> SimpleNamespace:
    w = np.array(words, dtype=np.uint32)
    return SimpleNamespace(words=w, lo=BASE, hi=BASE + 4 * len(w), seeds=lambda: [BASE])


def starts_of(words: list[int]) -> set[int]:
    starts, _ = discover(module(words))
    return {int(BASE + 4 * s) for s in starts}


def test_an_adr_then_a_tail_call_names_the_next_function() -> None:
    # 0: caller: adr x4, F; mov; b tail (0x30); udf padding; F at 0x14: ldr; ...; br x2
    f = BASE + 0x14
    words = [PACIBSP, adr(4, BASE + 4, f), NOP, b(BASE + 12, BASE + 0x30), UDF,
             0xF941A400, 0x529F75E1, 0x72A0C041, 0xF9400008, 0xF944B502, 0xD61F0040, UDF,
             PACIBSP, RET]
    assert f in starts_of(words)


def test_a_jump_table_anchor_is_no_start() -> None:
    # adr x9, case0; ldrb w10, [x8, x10]; add x9, x9, w10, uxtb #2; br x9; case0: nop; ret
    words = [PACIBSP, adr(9, BASE + 4, BASE + 0x14), 0x3869690A, 0x8B2A0929, 0xD61F0120, NOP, RET]
    assert BASE + 0x14 not in starts_of(words)
