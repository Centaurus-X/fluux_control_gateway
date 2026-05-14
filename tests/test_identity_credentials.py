from product_proxy_gateway.identity import create_password_hash, hash_token, verify_password


def test_password_hash_verification():
    stored_hash = create_password_hash("secret")
    assert stored_hash.startswith("pbkdf2-sha256-v1$")
    assert verify_password("secret", stored_hash) is True
    assert verify_password("wrong", stored_hash) is False


def test_token_hash_is_not_plain_token():
    token_hash = hash_token("plain-token")
    assert token_hash.startswith("sha256-token-v1$")
    assert "plain-token" not in token_hash
