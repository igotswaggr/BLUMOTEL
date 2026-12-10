"""Waveform bar heights from raw PCM (no numpy needed)."""
from __future__ import annotations

import array
import math
from typing import List


def peaks(pcm: bytes, n: int = 140) -> List[float]:
    """Bar heights 0..1 (RMS per slice, gently compressed) from 16-bit mono PCM."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if not a:
        return [0.0] * n
    size = max(1, len(a) // n)
    vals = []
    for i in range(n):
        seg = a[i * size:(i + 1) * size]
        if not seg:
            vals.append(0.0)
            continue
        step = max(1, len(seg) // 400)                     # sample the slice: fast on long songs
        sub = seg[::step]
        vals.append(math.sqrt(sum(x * x for x in sub) / len(sub)) / 32768)
    top = max(vals) or 1.0
    return [min(1.0, (v / top) ** 0.7) for v in vals]
