import pytest

from security.masking import mask, mask_data


@pytest.mark.parametrize("rib", [
    "999780000000000000100101",
    "999 780 0000000000001001 01",
    "999-780-0000000000001001-01",
    "999 - 780 - 0000000000001001 - 01",
    "9997 8000 0000 0000 0010 0101",
    "999\u00a0780\u00a00000000000001001\u00a001",
    "999.780.0000000000001001.01",
    "999\u2013780\u20130000000000001001\u201301",
    "999\n780\n0000000000001001\n01",
])
def test_rib_is_masked(rib):
    assert mask(f"Mon RIB est {rib}, merci.") == "Mon RIB est [RIB ****0101], merci."


def test_iban_is_masked():
    assert mask("MA64 9997 8000 0000 0000 0010 0101") == "MA[RIB ****0101]"


@pytest.mark.parametrize("card", [
    "4111111111111111",
    "4111 1111 1111 1111",
    "4111-1111-1111-1111",
    "4111 - 1111 - 1111 - 1111",
    "4111  1111  1111  1111",
])
def test_card_is_masked(card):
    assert mask(f"carte {card} perdue") == "carte [CARTE ****1111] perdue"


@pytest.mark.parametrize("card", ["3782 822463 10005", "3782-822463-10005"])
def test_15_digit_card_is_masked(card):
    assert mask(card) == "[CARTE ****0005]"


@pytest.mark.parametrize("phone", [
    "0612345678",
    "06 12 34 56 78",
    "06-12-34-56-78",
    "07.12.34.56.78",
    "0522-123456",
    "+212 6 12 34 56 78",
    "+212612345678",
    "00212-612-345678",
    "+212 (0) 612 345 678",
    "+33 6 12 34 56 78",
])
def test_phone_is_masked(phone):
    assert mask(f"Appelez le {phone}.") == "Appelez le [TEL]."


@pytest.mark.parametrize("text", [
    "Emprunt de 100 000 MAD sur 60 mois à 5 %",
    "Mensualité : 1 887,12 MAD",
    "Compte ACC-1001, carte CARD-1001",
    "Carte terminée par 4242",
    "Opération du 2026-12-26 à 22:51:00",
    "Solde en centimes : 1250050",
])
def test_ordinary_text_is_unchanged(text):
    assert mask(text) == text


def test_mask_is_idempotent():
    once = mask("RIB 999780000000000000100101, tél 0612345678")
    assert mask(once) == once


def test_nested_data_is_masked():
    data = {"a": ["4111 1111 1111 1111", ("0612345678",)], "b": 1250050, "c": None}
    assert mask_data(data) == {"a": ["[CARTE ****1111]", ("[TEL]",)], "b": 1250050, "c": None}
