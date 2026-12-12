"""ReviewBudgetExhaustedError — the review hit its conversation budget."""


class ReviewBudgetExhaustedError(Exception):
    """Raised when a review reaches one of its finite execution budgets.

    Exhaustion stops the owning phase, advisor correction loop, or top-level
    conversation sequence before an unassessed or partial result can escape.
    """
