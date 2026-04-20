"""
Base protocol for modular signal scorers.

Task #7 foundation. Defines the contract each per-dimension scorer
(TrendScorer, MomentumScorer, etc.) must satisfy, plus a uniform
result type that the future SignalComposer will assemble into a
full ``TradingSignal``.

The protocol is intentionally narrow:
    score(df) -> ScorerResult

No config injection at the protocol level — concrete scorers may
take config via __init__. This keeps the protocol reusable across
scorers with wildly different parameters (indicator periods, weights,
thresholds) without forcing a generic Config on the interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    import pandas as pd


@dataclass(frozen=True)
class ScorerResult:
    """Output of a single dimension scorer.

    Each scorer produces a score in the range [-100, +100] and a details
    dict explaining which sub-components contributed to the score (for
    diagnostics, Telegram breakdowns, and audit trails).

    Attributes:
        score: Dimension score in [-100, +100].
        details: Component breakdown — sub-scores, indicator values,
            regime flags, anything that helps explain why ``score`` has
            the value it does. Keys are scorer-specific.

    Why frozen: results are read-heavy (composer + validators +
    telegram formatter read the same instance); preventing mutation
    after construction catches accidental propagation bugs early.
    """

    score: float
    details: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate the score is within the documented range. Raising at
        construction is cheap and catches regressions where a scorer
        forgets to clip into [-100, +100].
        """
        if not (-100.0 <= self.score <= 100.0):
            raise ValueError(f"ScorerResult.score must be in [-100, 100]; got {self.score}")


@runtime_checkable
class BaseScorer(Protocol):
    """Protocol for a single-dimension signal scorer.

    Implementations must expose a ``score(df)`` method that accepts a
    pandas DataFrame with precomputed indicators and returns a
    :class:`ScorerResult`. The contract deliberately omits any
    construction parameters — concrete classes parameterize themselves
    via __init__ however they like.

    ``runtime_checkable`` lets tests assert ``isinstance(x, BaseScorer)``
    for mock/fake scorers without forcing them to inherit explicitly.

    Future concrete implementations (per
    ``docs/plans/2026-04-19-god-class-split.md``):

    - ``src/signals/scorers/trend.py``        TrendScorer
    - ``src/signals/scorers/momentum.py``     MomentumScorer
    - ``src/signals/scorers/volatility.py``   VolatilityScorer
    - ``src/signals/scorers/volume.py``       VolumeScorer
    - ``src/signals/scorers/mean_reversion.py`` MeanReversionScorer
    """

    def score(self, df: pd.DataFrame) -> ScorerResult:
        """Compute the score for this dimension from an indicator-rich DataFrame.

        Args:
            df: DataFrame whose last row carries the indicator values this
                scorer reads. The caller (composer or test) is responsible
                for feeding a frame with the required indicators already
                calculated.

        Returns:
            ScorerResult with ``score`` in [-100, +100] and a details dict.
        """
        ...
