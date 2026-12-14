from forestwatch.operations import SlidingWindowLimiter


def test_sliding_window_limiter_blocks_then_expires_oldest_entry():
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60)

    assert limiter.acquire(now=0) == (True, 0)
    assert limiter.acquire(now=10) == (True, 0)
    allowed, retry_after = limiter.acquire(now=20)
    assert not allowed
    assert retry_after == 40
    assert limiter.acquire(now=60) == (True, 0)
