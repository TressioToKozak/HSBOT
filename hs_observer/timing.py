"""Shared timing limits for the observer and action gates."""
MAX_AGE_SECONDS = 7.0


def recorded_age_limit(report):
    """Keep archived diagnostics comparable to their original configuration."""
    value = report.get('freshness', {}).get('max_live_age_seconds', 5)
    return value if type(value) in (int, float) and value in (5, 7) else 5
