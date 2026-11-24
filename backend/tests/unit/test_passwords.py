"""QA-SEC-004: password storage."""

from app.platform.identity.passwords import PasswordHasher


def test_hash_is_salted_and_verifies() -> None:
    h = PasswordHasher(n=2**10)
    a, b = h.hash("s3cret"), h.hash("s3cret")
    assert a != b  # random salt
    assert a.startswith("scrypt$1024$8$1$")
    assert h.verify("s3cret", a) and h.verify("s3cret", b)
    assert not h.verify("S3cret", a)


def test_malformed_or_foreign_hash_never_verifies() -> None:
    h = PasswordHasher(n=2**10)
    for stored in ["", "plain", "bcrypt$x$y$z$a$b", "scrypt$notint$8$1$AA==$AA=="]:
        assert h.verify("anything", stored) is False


def test_needs_rehash_when_cost_changes() -> None:
    old = PasswordHasher(n=2**10).hash("pw")
    assert PasswordHasher(n=2**11).needs_rehash(old)
    assert not PasswordHasher(n=2**10).needs_rehash(old)


def test_default_cost_matches_project1_baseline() -> None:
    assert PasswordHasher().n == 2**14
