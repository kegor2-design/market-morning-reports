"""Isolated demonstration logic for the autonomous problem-solving loop."""


def normalize_allocations(weights):
    """Return positive allocation weights normalized to sum to one."""
    values = list(weights)
    if not values:
        raise ValueError("at least one weight is required")
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           or value <= 0 for value in values):
        raise ValueError("weights must be positive numbers")
    total = sum(values)
    return [value / total for value in values]
