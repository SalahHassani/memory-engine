from app.security.redaction import Redactor


def test_iban_is_masked_and_restored():
    r = Redactor()
    text = "My IBAN is DE89 3704 0044 0532 0130 00, please pay."
    out = r.redact(text)
    assert "3704" not in out and "[IBAN_1]" in out
    assert r.restore(out) == text


def test_invalid_iban_is_left_alone():
    assert Redactor().redact("Code DE00 1234 5678 9012 3456 78").count("IBAN") == 0


def test_card_number_luhn():
    r = Redactor()
    assert "[CARD_1]" in r.redact("card 4111 1111 1111 1111 exp 12/29")
    assert "CARD" not in Redactor().redact("order 1234 5678 9012 3456")  # fails Luhn


def test_email_phone_password_taxid_address():
    r = Redactor()
    text = (
        "Mail me at anna.k@example.de or call +49 151 23456789. "
        "Passwort: hunter2! Steuer-ID 12 345 678 901. "
        "I live at Hauptstraße 12, 80331 München."
    )
    out = r.redact(text)
    for secret in ("anna.k@example.de", "23456789", "hunter2", "678 901", "Hauptstraße 12", "80331"):
        assert secret not in out, secret
    for ph in ("[EMAIL_1]", "[PHONE_1]", "[PASSWORD_1]", "[TAX_ID_1]", "[ADDRESS_1]"):
        assert ph in out, ph
    assert r.restore(out) == text


def test_german_local_phone():
    out = Redactor().redact("Ruf an: 030 12345678")
    assert "[PHONE_1]" in out


def test_same_value_same_placeholder_across_texts():
    r = Redactor()
    a = r.redact("email a@b.de")
    b = r.redact("again a@b.de and c@d.de")
    assert a == "email [EMAIL_1]"
    assert b == "again [EMAIL_1] and [EMAIL_2]"


def test_allowed_categories_pass_through():
    r = Redactor(allowed=frozenset({"email"}))
    assert r.redact("a@b.de") == "a@b.de"


def test_ordinary_text_untouched():
    text = "On 2026-11-03 I walked 12 km and paid 45 euros. It was 3:30 pm."
    assert Redactor().redact(text) == text


def test_restore_ignores_unknown_placeholders():
    r = Redactor()
    assert r.restore("hi [EMAIL_9]") == "hi [EMAIL_9]"


def test_public_helplines_not_masked():
    assert Redactor().redact("TelefonSeelsorge 0800 111 0 111") == "TelefonSeelsorge 0800 111 0 111"
