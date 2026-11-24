from app.core.rate_limit import SlidingWindowLimiter


def test_sliding_window_blocks_then_recovers() -> None:
    t = [0.0]
    lim = SlidingWindowLimiter(3, 60, now=lambda: t[0])
    assert all(lim.allow("ip") for _ in range(3))
    assert not lim.allow("ip")
    assert lim.allow("other-ip")  # keys are independent
    t[0] = 60.0
    assert lim.allow("ip")
