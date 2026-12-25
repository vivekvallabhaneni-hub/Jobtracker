"""Port of TokenCipherTest.java and GmailLinkTest.java."""
import base64

import pytest

from app.gmail.cipher import TokenCipher
from app.gmail.review import gmail_link

SECRET = "a-development-secret-that-is-long-enough-123"


def test_round_trips_and_never_repeats():
    c = TokenCipher("", SECRET)
    a, b = c.encrypt("1//refresh-token"), c.encrypt("1//refresh-token")
    assert a != b and "refresh-token" not in a
    assert c.decrypt(a) == "1//refresh-token" and c.decrypt(b) == "1//refresh-token"


def test_a_different_key_cannot_read_it():
    k1 = base64.b64encode(bytes(32)).decode()
    k2 = base64.b64encode(bytes([1]) + bytes(31)).decode()
    stored = TokenCipher(k1, "s").encrypt("secret")
    with pytest.raises(RuntimeError):
        TokenCipher(k2, "s").decrypt(stored)


def test_tampered_data_is_rejected():
    c = TokenCipher("", SECRET)
    stored = c.encrypt("secret")
    tampered = stored[:-3] + ("BBB" if stored.endswith("AAA") else "AAA")
    with pytest.raises(RuntimeError):
        c.decrypt(tampered)


def test_signatures_detect_changes():
    c = TokenCipher("", SECRET)
    sig = c.sign("payload")
    assert c.verify_signature("payload", sig)
    assert not c.verify_signature("payload2", sig)


def test_a_key_of_the_wrong_size_is_refused():
    with pytest.raises(RuntimeError):
        TokenCipher(base64.b64encode(bytes(16)).decode(), "s")


def test_the_java_derivation_is_kept():
    """Same key derivation as the Java TokenCipher, so tokens it stored still decrypt (checked against Java output)."""
    import hashlib
    c = TokenCipher("", SECRET)
    assert c._key == hashlib.sha256(("gmail-token-key|" + SECRET).encode()).digest()


def test_opens_the_conversation_by_its_thread_id_not_the_message_id():
    assert gmail_link("vivek@gmail.com", "19aaaaaaaaaaaaaa", "19bbbbbbbbbbbbbb") == "https://mail.google.com/mail/u/vivek@gmail.com/#all/19aaaaaaaaaaaaaa"


def test_uses_the_message_id_only_when_there_is_no_thread_id():
    assert gmail_link("vivek@gmail.com", None, "19bbbbbbbbbbbbbb").endswith("/#all/19bbbbbbbbbbbbbb")
    assert gmail_link("vivek@gmail.com", "", "19bbbbbbbbbbbbbb").endswith("/#all/19bbbbbbbbbbbbbb")


def test_plus_signs_in_the_address_are_encoded():
    assert "/u/vivek%2Bjobs@gmail.com/#all/" in gmail_link("vivek+jobs@gmail.com", "19a1b2c3d4e5f607", None)


def test_falls_back_to_the_first_signed_in_account_when_the_mailbox_is_unknown():
    assert gmail_link(None, "19a1b2c3d4e5f607", None) == "https://mail.google.com/mail/u/0/#all/19a1b2c3d4e5f607"


def test_anything_that_is_not_a_gmail_id_is_never_put_into_a_url():
    assert gmail_link("a@gmail.com", None, None) is None
    assert gmail_link("a@gmail.com", "x/../../evil?q=1#", "also bad/") is None
    assert gmail_link("a@gmail.com", "", "") is None
