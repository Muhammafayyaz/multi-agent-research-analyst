"""Per-run token budget tracking and enforcement."""

from dataclasses import dataclass


class BudgetExceeded(Exception):
    """Raised when a run exceeds its configured token budget."""


@dataclass
class BudgetTracker:
    """Tracks token consumption for a single research run and enforces max_tokens."""

    max_tokens: int
    used_tokens: int = 0

    def record_usage(self, tokens: int) -> int:
        """Add tokens to used_tokens and raise BudgetExceeded if limit is exceeded."""
        if tokens < 0:
            raise ValueError("tokens must be non-negative")
        self.used_tokens += tokens
        self.check()
        return self.used_tokens

    def check(self) -> None:
        """Raise BudgetExceeded if used_tokens exceeds max_tokens."""
        if self.used_tokens > self.max_tokens:
            raise BudgetExceeded(
                f"Token budget exceeded: used {self.used_tokens} > max {self.max_tokens}"
            )

    @property
    def remaining(self) -> int:
        """Return remaining token budget (clamped at 0)."""
        return max(0, self.max_tokens - self.used_tokens)
