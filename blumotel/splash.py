"""Start-up animation plan: logo fades in on a blank window, fades out, then the app slides up and fades in."""
from __future__ import annotations

from typing import List, NamedTuple

PHASE_LOGO_IN, PHASE_HOLD, PHASE_LOGO_OUT, PHASE_SWAP, PHASE_APP_IN = "logo_in", "hold", "logo_out", "swap", "app_in"
SLIDE_PX = 44


class Step(NamedTuple):
    phase: str
    alpha: float       # whole-window opacity 0..1
    delay: int         # ms until the next step
    offset: int        # vertical slide offset in px (0 = final position); positive = lower than final


def smooth(t: float) -> float:
    """Ease in-out (smoothstep) so fades start and end gently."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def plan(logo_in_steps: int = 12, hold_ms: int = 850, logo_out_steps: int = 16, app_in_steps: int = 22,
         step_ms: int = 16, slide_px: int = SLIDE_PX) -> List[Step]:
    out: List[Step] = []
    for i in range(1, logo_in_steps + 1):
        out.append(Step(PHASE_LOGO_IN, smooth(i / logo_in_steps), step_ms, 0))
    out.append(Step(PHASE_HOLD, 1.0, hold_ms, 0))
    for i in range(1, logo_out_steps + 1):
        out.append(Step(PHASE_LOGO_OUT, 1.0 - smooth(i / logo_out_steps), step_ms, 0))
    out.append(Step(PHASE_SWAP, 0.0, 60, slide_px))              # blank frame: overlay removed, window moved down
    for i in range(1, app_in_steps + 1):
        t = i / app_in_steps
        out.append(Step(PHASE_APP_IN, smooth(min(1.0, t * 1.15)), step_ms, round(slide_px * (1 - ease_out(t)))))
    return out
