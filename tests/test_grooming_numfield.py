"""The panel's number fields take typed text as Houdini 22.0.466's float parms do (measured with hython:
"," is an error, constant math is evaluated, "-2^2" is 4, "^" reads left to right, 1/0 is 0)."""

import pytest

from tools.fx.grooming import numfield as N


@pytest.mark.parametrize("text, value", [
    ("1.5", 1.5), ("1.500", 1.5), ("1500", 1500.0), (" 2 ", 2.0), (".5", 0.5), ("5.", 5.0), ("+5", 5.0),
    ("010", 10.0), ("1e3", 1000.0), ("1E3", 1000.0), ("1e+3", 1000.0), ("1e-3", 0.001),
    ("1_500", 1500.0), ("1_5", 15.0), ("5_", 5.0),
    ("2*3", 6.0), ("2 * 3", 6.0), ("2*-3", -6.0), ("1/2", 0.5), ("7/2", 3.5), ("0.1+0.2", pytest.approx(0.3)),
    ("(1+2)*3", 9.0), ("2^3", 8.0), ("2^3^2", 64.0), ("-2^2", 4.0), ("2^-1", 0.5), ("--5", 5.0), ("+-5", -5.0),
    ("- 5", -5.0), ("7%3", 1.0), ("-7%3", -1.0), ("1/0", 0.0), ("0/0", 0.0), ("7%0", 0.0),
])
def test_reads_what_houdini_reads(text, value) -> None:
    assert N.parse(text) == value


@pytest.mark.parametrize("text", [
    "1,500", "1,5", "1,000.5", "-,5", "2,*3",            # "," is never a decimal or thousands separator
    "", "  ", "-", "abc", "nan", "inf", "pi", "()", "(2", "2)", "0.5*", "*2", "=5", "2**3", "1<2",
    "0x10", "12abc", "2 3", "1 500", "2(3)", "1.5.5", "1..5", "1e", ".e3", "1.5e2.5", "5=", "_5",
    "10°", "×2", "50%", "１５", "−5", "1e999", "10^999", "(-8)^0.5",
])
def test_refuses_what_is_not_a_number(text) -> None:
    assert N.parse(text) is None


def test_a_field_takes_its_own_units() -> None:
    assert N.parse("50%", ("%",)) == 50.0 and N.parse("2*25 %", ("%",)) == 50.0
    assert N.parse("150 /cm²", N.PER_CM2) == 150.0 and N.parse("150/cm2", N.PER_CM2) == 150.0
    assert N.parse("10°", N.DEGREES) == 10.0 and N.parse("-7.5 deg", N.DEGREES) == -7.5
    assert N.parse("30 Degrees", N.DEGREES) == 30.0
    assert N.parse("×1.5", N.TIMES) == 1.5 and N.parse("x1.5", N.TIMES) == 1.5 and N.parse("1.5×", N.TIMES) == 1.5
    assert N.parse("%", ("%",)) is None and N.parse("5 cm", ("%",)) is None
    assert N.parse(None) is None and N.parse(True) is None and N.parse(float("nan")) is None
    assert N.parse(3) == 3.0


def test_shown_without_a_separator_or_trailing_zeros() -> None:
    assert N.text(1500) == "1500" and N.text(7000.0) == "7000" and N.text(1234567.0) == "1234567"
    assert N.text(1.5) == "1.5" and N.text(2.0) == "2" and N.text(150.7) == "150.7"
    assert N.text(1 / 3) == "0.3333" and N.text(0.1 + 0.2) == "0.3" and N.text(-0.00001) == "0"
    assert N.text(-7.5) == "-7.5" and N.text(2.0 / 3, 3) == "0.667"
    assert N.text(1234.5678) == "1234.57" and N.text(150.123456) == "150.123"      # six digits: a field stays readable
    assert N.text(12345678.9) == "12345679"                                        # the whole part is never cut
    for v in (1500.0, 0.25, -12.5, 20000.0):
        assert N.parse(N.text(v)) == v


def test_whole_numbers_round_half_away_from_zero_as_a_houdini_int_parm() -> None:
    assert [N.whole(v) for v in (2.7, -2.7, 3.5, 2.5, -2.5, 2.4)] == [3, -3, 4, 3, -3, 2]


def test_a_drag_lands_on_a_short_number() -> None:
    assert N.dragged(151.23456) == 151.0 and N.dragged(0.123456) == 0.123 and N.dragged(1234.5678) == 1235.0
    assert N.dragged(0.0) == 0.0 and N.dragged(-7.4999) == -7.5


def test_the_refusal_says_what_and_what_stays() -> None:
    assert N.refusal("abc", "Density", "150") == '"abc" is not a number: Density stays 150'
    assert N.refusal("1,500", "Density", "150") == \
        '"1,500" is not a number: Density stays 150 (decimals take ".", no thousands separator)'
    assert N.refusal("x", "Density", "") == '"x" is not a number: Density is unchanged'


def test_a_units_word_gives_the_suffixes_a_field_takes() -> None:
    assert N.units_of("/cm²") == N.PER_CM2 and N.units_of("°") == N.DEGREES
    assert N.units_of("%") == ("%",) and N.units_of("cm") == ("cm",) and N.units_of("") == ()
    assert N.units_of(None) == ()
