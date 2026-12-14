from app.core.security import create_access_token, decode_token


def test_access_token_roundtrip():
    token = create_access_token("user-1", "user", {"foo": "bar"})
    payload = decode_token(token, expected_type="access")
    assert payload["sub"] == "user-1"
    assert payload["role"] == "user"
    assert payload["foo"] == "bar"
