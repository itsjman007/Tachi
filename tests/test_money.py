"""Real money is never pressed: everything the old check stopped, more currencies, and the bot's own buttons still work."""
import re

import pytest

from crow.engine import core

OLD = re.compile(r"(Rs\.?|₹|\$|¥|€|£|USD|PKR)\s*[\d,.]+|[\d,.]+\s*(Rs|₹|\$|¥|€|£|USD|PKR)", re.I)
PRICES = ["Rs 1,300", "Rs.280", "₹89", "$4.99", "¥30", "€ 5,49", "£1", "USD 9.99", "PKR 1400", "4.99$", "99 Rs", "1,400.00 PKR",
          "R$ 24,90", "RM 21.90", "Rp 79.000", "₱249", "฿169", "₫129.000", "₩6,500", "249 ₽", "169 TL", "19,99 zł", "49 kr", "NT$150", "HK$ 38", "S$6.98", "AED 18.99", "SAR 18.99", "EGP 249"]
BUTTONS = ["Claim", "Claim All", "Free", "Go", "Quick Claim", "Challenge", "Skip", "Confirm", "Recruit x10", "Sweep All", "Dispatch", "Attack 5", "Donate", "Refine", "OK", "Quick Select", "Daily Pack",
           "Attempts Left: 3/5", "Free Refresh (2)", "Claimed 12/30", "Lv. 45", "Refresh 30", "Tap anywhere blank to exit"]


@pytest.mark.parametrize("text", PRICES)
def test_prices_are_stopped(text):
    assert core._is_paid(text) or core._bare_price(text), text
    assert core._is_paid(f"Buy {text}") or core._bare_price(f"Buy {text}")


def test_nothing_the_old_check_stopped_gets_through():
    for cur in ("Rs", "Rs.", "₹", "$", "¥", "€", "£", "USD", "PKR", "usd", "pkr"):
        for n in ("1", "99", "4.99", "1,300", "1,300.00"):
            for gap in ("", " "):
                for text in (cur + gap + n, n + gap + cur, f"Pack {cur}{gap}{n} now"):
                    if OLD.search(text):
                        assert core.MONEY_RE.search(text) and core._is_paid(text), text


@pytest.mark.parametrize("text", ["4.99", "XX 500", "1,300.00 zz", "12.000 abc"])
def test_a_bare_price_counts_as_money(text):
    assert core._bare_price(text)


@pytest.mark.parametrize("text", BUTTONS)
def test_the_bots_own_buttons_still_work(text):
    assert not core._is_paid(text) and not core._bare_price(text)