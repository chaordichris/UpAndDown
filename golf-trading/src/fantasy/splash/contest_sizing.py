"""Field-size and payout assumptions for non-guaranteed ("RESIZABLE") Splash contests.

Splash's `resizing_mode` on a contest is either `GUARANTEED` (prize pool fixed
regardless of how many entries lock in) or `RESIZABLE` (Splash pays out
proportional to actual entries at lock, not the advertised cap). The pipeline's
capture stage fetches the contest mid-fill, so for a RESIZABLE contest the
displayed prize pool and payout table describe an outcome that may not exist by
lock time.

This module has no ground truth on Splash's actual resizing algorithm (no
RESIZABLE fixture data has been observed at multiple fill levels). It applies
the standard non-guaranteed-DFS convention — payout held to a constant share of
entries collected — as an explicitly flagged approximation, not a confirmed
mechanic.
"""

from __future__ import annotations

from src.fantasy.splash.models import SplashContest, SplashPayout
from src.storage.hashing import stable_hash

RESIZABLE = "RESIZABLE"


def is_resizable(contest: SplashContest) -> bool:
    """True if Splash may shrink this contest's field and prize pool at lock."""
    return contest.resizing_mode == RESIZABLE


def conservative_field_size(contest: SplashContest, fallback: int) -> int:
    """Worst-case field size: locks right now, no further entries.

    Only applies to RESIZABLE contests with a known fill count. GUARANTEED
    contests (and RESIZABLE contests missing a fill count) fall back to
    `max_entries` — assuming a full field is already the conservative
    direction there, since it understates rather than overstates our win
    probability.
    """
    if is_resizable(contest) and contest.filled_entries:
        return contest.filled_entries
    return contest.max_entries or fallback


def field_size_at_fraction(contest: SplashContest, fraction: float, fallback: int) -> int:
    """Interpolate field size between the worst case (0.0) and the cap (1.0).

    Used by the sensitivity sweep to show how the conservative "play" call
    degrades between "locks now" and "fills to cap". `fraction` outside
    [0, 1] extrapolates rather than clamping, matching the sensitivity
    harness's existing multiplier-style axes.
    """
    worst = conservative_field_size(contest, fallback)
    cap = contest.max_entries or fallback
    return round(worst + fraction * (cap - worst))


def scale_payout_ladder(
    payout_ladder: tuple[SplashPayout, ...],
    assumed_field_size: int,
    max_entries: int | None,
) -> tuple[SplashPayout, ...]:
    """Scale a payout table proportionally to an assumed (smaller) field size.

    No-op when there's nothing to scale against (`max_entries` unknown) or the
    assumed field already meets/exceeds the cap.
    """
    if not max_entries or assumed_field_size >= max_entries:
        return payout_ladder
    ratio = assumed_field_size / max_entries
    return tuple(
        SplashPayout(
            label=payout.label,
            start_rank=payout.start_rank,
            end_rank=payout.end_rank,
            amount_cents=round(payout.amount_cents * ratio),
            order=payout.order,
            inputs_hash=stable_hash(
                {
                    "source_inputs_hash": payout.inputs_hash,
                    "assumed_field_size": assumed_field_size,
                    "max_entries": max_entries,
                }
            ),
        )
        for payout in payout_ladder
    )
