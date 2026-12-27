import math
import sys

import pytest

from tomlkit import dumps
from tomlkit import parse
from tomlkit.exceptions import EmptyTableNameError
from tomlkit.exceptions import InternalParserError
from tomlkit.exceptions import InvalidControlChar
from tomlkit.exceptions import InvalidNumberError
from tomlkit.exceptions import InvalidUnicodeValueError
from tomlkit.exceptions import ParseError
from tomlkit.exceptions import UnexpectedCharError
from tomlkit.items import Float
from tomlkit.items import Integer
from tomlkit.items import StringType
from tomlkit.parser import Parser


def test_parser_should_raise_an_internal_error_if_parsing_wrong_type_of_string() -> (
    None
):
    parser = Parser('"foo"')

    with pytest.raises(InternalParserError) as e:
        parser._parse_string(StringType.SLL)

    assert e.value.line == 1
    assert e.value.col == 0


def test_parser_should_raise_an_error_for_empty_tables() -> None:
    content = """
[one]
[]
"""

    parser = Parser(content)

    with pytest.raises(EmptyTableNameError) as e:
        parser.parse()

    assert e.value.line == 3
    assert e.value.col == 1


@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_parser_reports_the_same_position_regardless_of_line_ending(
    line_ending: str,
) -> None:
    content = line_ending.join(["a = 1", "b = 2", "c = @", "d = 4"]) + line_ending

    with pytest.raises(UnexpectedCharError) as e:
        Parser(content).parse()

    assert e.value.line == 3
    assert e.value.col == 4


def test_parser_reports_the_right_position_for_mixed_line_endings() -> None:
    content = "a = 1\r\nb = 2\nc = @\r\n"

    with pytest.raises(UnexpectedCharError) as e:
        Parser(content).parse()

    assert e.value.line == 3
    assert e.value.col == 4


def test_parser_should_raise_an_error_if_equal_not_found() -> None:
    content = """[foo]
a {c = 1, d = 2}
"""
    parser = Parser(content)
    with pytest.raises(UnexpectedCharError):
        parser.parse()


def test_array_close_after_value_round_trips() -> None:
    # The parser skips the value attempt when it is sitting on the closing
    # "]" (a value-less position: an empty or trailing-comma array). This is a
    # pure optimisation -- valid arrays going through that branch must still
    # round-trip byte-for-byte.
    for content in (
        "a = []",
        "a = [ ]",
        "a = [1]",
        "a = [1,]",
        "a = [1, 2]",
        "a = [1, 2, ]",
        "a = [\n  1,\n  2,\n]",
        "a = [[1], [2]]",
        "a = [{b = 1}]",
    ):
        assert Parser(content).parse().as_string() == content


def test_malformed_array_still_raises() -> None:
    # ...and malformed arrays must still raise: the skip applies only to "]",
    # never to a real value start (which must still be parsed) nor to "," (so a
    # leading/double comma keeps erroring).
    for content in ("a = [, 1]", "a = [1 2]", "a = [1, , 2]", "a = [@]"):
        with pytest.raises(UnexpectedCharError):
            Parser(content).parse()


def test_array_with_malformed_element_raises() -> None:
    # An element that starts to parse like a value but then hits an
    # unexpected char (e.g. an inline table missing its "=" or "}") must
    # surface the error instead of being swallowed and silently dropped,
    # which left the array truncated to whatever parsed before it.
    for content in (
        "a = [{1]",
        "a = [{a]",
        "a = [1, {2]",
        "a = [{a = 1}, {2]",
        "a = [[1, {x]]",
        "a = [{a.b]",
    ):
        with pytest.raises(UnexpectedCharError):
            Parser(content).parse()


def test_parse_multiline_string_ignore_the_first_newline() -> None:
    content = 'a = """\nfoo\n"""'
    parser = Parser(content)
    assert parser.parse() == {"a": "foo\n"}

    content = 'a = """\r\nfoo\n"""'
    parser = Parser(content)
    assert parser.parse() == {"a": "foo\n"}


def test_parse_multiline_basic_string_with_crlf() -> None:
    content = 'a = """foo\r\nbar"""'
    parser = Parser(content)
    assert parser.parse() == {"a": "foo\r\nbar"}


def test_parse_multiline_literal_string_with_crlf() -> None:
    content = "a = '''foo\r\nbar'''"
    parser = Parser(content)
    assert parser.parse() == {"a": "foo\r\nbar"}


def test_multiline_string_body_round_trips() -> None:
    # The multiline body is consumed by a bulk scan that stops at the
    # delimiter / escape / CR / invalid control char, leaving raw LF and tab
    # inside the run. Bodies spanning many lines must round-trip byte-for-byte,
    # incl. mixed LF/CRLF, tabs and a lone (non-closing) quote inside.
    for delim in ('"""', "'''"):
        for body in (
            "line1\nline2\nline3\n",
            "with\ttabs\tand\nnewlines\n",
            "crlf\r\nand\r\nlf\nmixed",
            f"a lone {delim[0]} quote inside",
            f"two {delim[0] * 2} quotes inside",
            "trailing spaces   \n   leading",
        ):
            content = f"a = {delim}{body}{delim}"
            assert Parser(content).parse().as_string() == content


def test_multiline_string_still_rejects_control_chars() -> None:
    # The bulk scan must stop at a bare CR and at other control chars so the
    # per-char branches still reject them (raw LF and tab stay allowed).
    for bad in ("\r", "\x00", "\x0c", "\x1f", "\x7f"):
        content = f'a = """ok{bad}bad"""'
        with pytest.raises(ParseError):
            Parser(content).parse()


def test_comment_body_round_trips() -> None:
    # The comment body is consumed by a bulk scan that stops at the line
    # break or at an invalid control char. Comments with tabs, quotes and
    # non-ASCII text must round-trip byte-for-byte, with LF and CRLF endings.
    for comment in ("# plain", "#\ttab\tand # hash", "# é 中 😀 '\"", "#"):
        for newline in ("\n", "\r\n", ""):
            content = f"a = 1 {comment}{newline}{comment}{newline}"
            assert Parser(content).parse().as_string() == content


def test_comment_still_rejects_control_chars() -> None:
    # The bulk scan must stop at the control chars that are invalid in a
    # comment, so they are still rejected at their own position.
    for bad in ("\x00", "\x0c", "\x1f", "\x7f"):
        content = f"a = 1\n# ok{bad}bad\n"
        with pytest.raises(InvalidControlChar) as e:
            Parser(content).parse()

        assert e.value.line == 2
        assert e.value.col == 4


@pytest.mark.parametrize(
    "content",
    [
        r'a = "\uD800"',
        r'a = "\uDFFF"',
        r'a = "\U0000D800"',
        r'a = "\U0000DFFF"',
        r'a = "\U0000DC00"',
    ],
)
def test_parser_rejects_surrogate_unicode_escapes(content: str) -> None:
    parser = Parser(content)
    with pytest.raises(InvalidUnicodeValueError):
        parser.parse()


@pytest.mark.parametrize(
    "content",
    [
        r'a = "\u12_3"',
        r'a = "\u 123"',
        r'a = "\u+123"',
        r'a = "\u1_23"',
        r'a = "\U0010_FFFF"',
        r'a = "\U0000_0041"',
    ],
)
def test_parser_rejects_non_hex_unicode_escapes(content: str) -> None:
    parser = Parser(content)
    with pytest.raises(InvalidUnicodeValueError):
        parser.parse()


@pytest.mark.parametrize(
    "content",
    [
        "a\tb = 1",
        "[a\tb]",
        "x.y\tz = 1",
    ],
)
def test_parser_rejects_tab_in_bare_key(content: str) -> None:
    parser = Parser(content)
    with pytest.raises(ParseError):
        parser.parse()


@pytest.mark.parametrize(
    "content",
    [
        "[a.b]\n[a]\n[a.b]",
        "[a.b]\nx = 1\n[a]\n[a.b]\ny = 2",
        "[a.b.c]\n[a]\n[a.b.c]",
        "[a.b]\n[a.c]\n[a]\n[a.b]",
    ],
)
def test_parser_rejects_table_redefined_after_parent(content: str) -> None:
    parser = Parser(content)
    with pytest.raises(ParseError):
        parser.parse()


@pytest.mark.parametrize(
    "content",
    [
        "[[a]b",
        "[[a]",
        "[[a]x\ny = 1",
        "[[a.b]x",
    ],
)
def test_parser_rejects_aot_header_missing_second_bracket(content: str) -> None:
    parser = Parser(content)
    with pytest.raises(ParseError):
        parser.parse()


@pytest.mark.skipif(
    not hasattr(sys, "get_int_max_str_digits"),
    reason="requires the int-from-string digit limit (3.9.14+/3.10.7+/3.11+)",
)
def test_parser_rejects_overlong_decimal_integer() -> None:
    # A decimal integer with more digits than Python's int-from-string limit
    # raises ValueError in int(); it must be reported as an invalid number, not
    # silently fall through to float() and become inf.
    parser = Parser("a = " + "9" * 4301)
    with pytest.raises(InvalidNumberError):
        parser.parse()

    # the value just under the limit is still a normal integer
    value = Parser("a = " + "9" * 4300).parse()["a"]
    assert isinstance(value, Integer)


def test_parser_accepts_uppercase_exponent_after_leading_zero() -> None:
    # Both "e" and "E" are valid exponent markers. A leading-zero mantissa was
    # only exempted from the "no leading zeros" rule for lowercase "0e", so
    # "0E2" and its signed forms were wrongly rejected as an invalid number.
    for raw in ("0E2", "0E+2", "0E-2", "+0E2", "-0E2"):
        value = Parser(f"a = {raw}").parse()["a"]
        assert isinstance(value, Float)
        assert value == float(raw)


@pytest.mark.parametrize("sign", ["", "+", "-"])
@pytest.mark.parametrize(
    "raw",
    [
        "Inf",
        "iNf",
        "inF",
        "INf",
        "InF",
        "iNF",
        "INF",
        "Nan",
        "nAn",
        "naN",
        "NAn",
        "NaN",
        "nAN",
        "NAN",
    ],
)
def test_parser_rejects_non_lowercase_special_floats(raw: str, sign: str) -> None:
    with pytest.raises(ParseError):
        parse(f"v = {sign}{raw}")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("inf", math.inf),
        ("+inf", math.inf),
        ("-inf", -math.inf),
        ("nan", math.nan),
        ("+nan", math.nan),
        ("-nan", math.nan),
        ("0E2", 0.0),
        ("+0E+2", 0.0),
        ("-0E-2", -0.0),
        ("1_2.3_4E+2", 1234.0),
        ("0xDe_Ad", 0xDEAD),
        ("0o7_5", 0o75),
        ("0b1_0", 0b10),
        ("1_000", 1000),
    ],
)
def test_parser_preserves_valid_numeric_literals(raw: str, expected: float) -> None:
    content = f"v = {raw}  # number\n"
    document = parse(content)
    value = document["v"]
    assert isinstance(value, (Integer, Float))
    if math.isnan(expected):
        assert math.isnan(value)
    else:
        assert value == expected
    assert dumps(document) == content


@pytest.mark.parametrize(
    "value",
    [
        "1\u0660",
        "0x1\u0660",
        "1.\u0660",
        "1e\u0661",
        "1\uff10",
        "1_\u0660",
    ],
)
def test_parser_rejects_non_ascii_digits_in_numbers(value: str) -> None:
    with pytest.raises(ParseError):
        parse(f"x = {value}\n")


@pytest.mark.parametrize(
    "doc",
    [
        "a=1\x0b\n",
        "a=1.5\x0c\n",
        "a=0x1\x0b\n",
        "a=0b1\x0b\n",
        "a=0o7\x0c\n",
        "a=+1\x0b\n",
        "a=-1.5\x0c\n",
        "a=1\x85\n",
        "a=1\xa0\n",
        "a=1\u2028",
        "a=1\u2029",
        "a=1\x0b\nb=2\n",
        "a=[1\x0b]\n",
        "a={b=1\x0c}\n",
    ],
)
def test_parser_rejects_non_toml_whitespace_after_numbers(doc: str) -> None:
    with pytest.raises(ParseError):
        parse(doc)


def test_parser_accepts_toml_whitespace_after_numbers() -> None:
    assert parse("a=1 \t\r\n").unwrap() == {"a": 1}
    assert parse("a=[ 1\t ]\n").unwrap() == {"a": [1]}


@pytest.mark.parametrize(
    ("doc", "line", "col", "context"),
    [
        ("a = [\r1]\n", 1, 5, "documents"),
        ("a = [1\r]\n", 1, 6, "documents"),
        ("a = [1,\r2]\n", 1, 7, "documents"),
        ("a = [\r\r\n1]\n", 1, 5, "documents"),
        ("a = [\r\n\r1]\n", 2, 0, "documents"),
        ("a = [\r", 1, 5, "documents"),
        ("a = [ # comment\r1]\n", 1, 15, "comments"),
        ("a = [ # comment\r]\n", 1, 15, "comments"),
        ("a = [ # comment\r", 1, 15, "comments"),
        ("a = [1, # comment\r\r\n]\n", 1, 17, "comments"),
        ("a = {\rb = 1}\n", 1, 5, "documents"),
        ("a = {b = 1\r}\n", 1, 10, "documents"),
        ("a = {b = 1,\rc = 2}\n", 1, 11, "documents"),
        ("a = {\r\r\nb = 1}\n", 1, 5, "documents"),
        ("a = {\r\n\rb = 1}\n", 2, 0, "documents"),
        ("a = { # comment\rb = 1}\n", 1, 15, "comments"),
        ("a = { # comment\r}\n", 1, 15, "comments"),
        ("a = {b = 1, # comment\r\r\n}\n", 1, 21, "comments"),
        ('a = """\\\n\r"""', 2, 0, "strings"),
        ('a = """\\\r\r\n"""', 1, 8, "strings"),
        ('a = """\\\r\n\r"""', 2, 0, "strings"),
        ('a = """\\ \r \n"""', 1, 9, "strings"),
        ('a = """\\\n  \r"""', 2, 2, "strings"),
        ('a = """\\\r"""', 1, 8, "strings"),
    ],
)
def test_parser_rejects_bare_cr(doc: str, line: int, col: int, context: str) -> None:
    with pytest.raises(InvalidControlChar) as exc:
        parse(doc)

    assert exc.value.line == line
    assert exc.value.col == col
    assert context in str(exc.value)


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        ("a = [\r\n1, # comment\r\n2,\r\n]\r\n", {"a": [1, 2]}),
        ("a = {\r\nb = 1, # comment\r\nc = 2,\r\n}\r\n", {"a": {"b": 1, "c": 2}}),
        ('a = """foo\\\r\n  bar"""\r\n', {"a": "foobar"}),
        ('a = """foo\\ \r\n\t\r\n  bar"""\r\n', {"a": "foobar"}),
        ("a = 1 # eof comment", {"a": 1}),
    ],
)
def test_parser_accepts_crlf_in_arrays_inline_tables_and_strings(
    doc: str, expected: dict[str, object]
) -> None:
    assert parse(doc).unwrap() == expected
