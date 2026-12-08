from datetime import timedelta

BUFFER_MINUTES = 15


def session_end(start, duration_minutes, include_buffer=True):
    """Allow time to reset the studio before the next booking."""
    if duration_minutes <= 0:
        raise ValueError("Studio duration must be positive")
    buffer = BUFFER_MINUTES if include_buffer else 0
    return start + timedelta(minutes=duration_minutes + buffer)


def overlaps(start, end, other_start, other_end):
    """Check whether two bookings share scheduled time."""
    return start < other_end and other_start < end


def available(start, duration_minutes, calendar):
    end = session_end(start, duration_minutes)
    return not any(overlaps(start, end, event.start, event.end) for event in calendar)
