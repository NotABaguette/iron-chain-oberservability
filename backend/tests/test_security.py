import pytest

from orechain.core.security import hash_password, verify_password


def test_hash_and_verify():
    h = hash_password("رمز-عبور 123")
    assert h.startswith("scrypt$")
    assert verify_password("رمز-عبور 123", h)
    assert not verify_password("wrong", h)
    assert hash_password("same") != hash_password("same")  # random salt


def test_bad_inputs():
    assert not verify_password("x", "garbage")
    assert not verify_password("x", "bcrypt$1$2$3$a$b")
    with pytest.raises(ValueError):
        hash_password("")


def test_session_secret_generated_once(tmp_settings):
    s1 = tmp_settings.session_secret
    assert len(s1) > 30
    assert (tmp_settings.data_dir / "secret.key").is_file()
    assert tmp_settings.session_secret == s1
    assert s1 not in repr(tmp_settings)
