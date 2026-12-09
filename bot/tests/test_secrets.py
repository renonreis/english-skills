"""The API key stays out of logs, reprs, and process arguments (spec 0004, AC-2)."""

import io

from loguru import logger

from tutor_bot import keychain, readiness
from tutor_bot.logs import KeyMask, mask_secrets

# Not a real key: the shape of one, so the pattern rule applies.
FAKE_KEY = "AIza" + "x" * 35
OTHER_KEY = "AIza" + "Y1_-" * 8 + "abc"


def test_mask_known_key_and_pattern():
    text = f"key={FAKE_KEY} other={OTHER_KEY} plain=hello"
    assert mask_secrets(text, FAKE_KEY) == "key=[key] other=[key] plain=hello"


def test_mask_a_key_outside_the_pattern():
    assert mask_secrets("sent short-secret-123 to Google", "short-secret-123") == "sent [key] to Google"


def test_mask_without_a_known_key():
    assert mask_secrets(f"oops {FAKE_KEY}", None) == "oops [key]"


def test_filter_masks_message_and_exception_text():
    # Built at run time, as the Keychain value is: a traceback's source lines never hold it.
    secret = "-".join(["short", "secret", "123"])
    mask = KeyMask()
    mask.remember(secret)
    sink = io.StringIO()
    handler = logger.add(sink, filter=mask, diagnose=False, backtrace=False, format="{message} | {exception}")
    try:
        try:
            raise RuntimeError(f"Google said: bad key {secret}")
        except RuntimeError:
            logger.exception(f"connect failed with {secret}")
    finally:
        logger.remove(handler)
    out = sink.getvalue()
    assert secret not in out
    assert "connect failed with [key]" in out
    assert "bad key [key]" in out


def test_key_found_repr_hides_the_key():
    assert FAKE_KEY not in repr(keychain.KeyFound(FAKE_KEY))


def test_readiness_repr_hides_the_key():
    state = readiness.Readiness()
    state.key = FAKE_KEY
    assert FAKE_KEY not in repr(state)


def test_interpret_security_results():
    assert keychain.interpret(0, f"{FAKE_KEY}\n".encode(), b"") == keychain.KeyFound(FAKE_KEY)
    assert keychain.interpret(44, b"", b"could not be found") == keychain.KeyMissing()
    assert keychain.interpret(0, b"\n", b"") == keychain.KeyMissing()
    assert keychain.interpret(51, b"", b"User interaction is not allowed.") == keychain.KeychainError(
        "User interaction is not allowed."
    )
    assert keychain.interpret(1, b"", b"") == keychain.KeychainError("security exited with 1")
