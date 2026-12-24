import io
import json
import os

from datetime import date
from datetime import datetime
from datetime import time
from types import MappingProxyType
from typing import Any
from typing import Callable

import pytest

import tomlkit

from tomlkit import dump
from tomlkit import dumps
from tomlkit import load
from tomlkit import loads
from tomlkit import parse
from tomlkit.exceptions import InvalidCharInStringError
from tomlkit.exceptions import InvalidControlChar
from tomlkit.exceptions import InvalidDateError
from tomlkit.exceptions import InvalidDateTimeError
from tomlkit.exceptions import InvalidNumberError
from tomlkit.exceptions import InvalidStringError
from tomlkit.exceptions import InvalidTimeError
from tomlkit.exceptions import UnexpectedCharError
from tomlkit.items import AoT
from tomlkit.items import Array
from tomlkit.items import Bool
from tomlkit.items import Date
from tomlkit.items import DateTime
from tomlkit.items import Float
from tomlkit.items import InlineTable
from tomlkit.items import Integer
from tomlkit.items import Key
from tomlkit.items import Table
from tomlkit.items import Time
from tomlkit.parser import Parser
from tomlkit.toml_document import TOMLDocument


def json_serial(obj: Any) -> str:
    """JSON serializer for objects not serializable by default json code"""
    if isinstance(obj, (datetime, date, time)):
        return obj.isoformat()

    raise TypeError(f"Type {type(obj)} not serializable")


@pytest.mark.parametrize(
    "example_name",
    [
        "example",
        "fruit",
        "hard",
        "sections_with_same_start",
        "pyproject",
        "0.5.0",
        "test",
        "newline_in_strings",
        "preserve_quotes_in_string",
        "string_slash_whitespace_newline",
        "table_names",
    ],
)
def test_parse_can_parse_valid_toml_files(
    example: Callable[[str], str], example_name: str
) -> None:
    assert isinstance(parse(example(example_name)), TOMLDocument)
    assert isinstance(loads(example(example_name)), TOMLDocument)


@pytest.mark.parametrize(
    "example_name",
    [
        "example",
        "fruit",
        "hard",
        "sections_with_same_start",
        "pyproject",
        "0.5.0",
        "test",
        "newline_in_strings",
        "preserve_quotes_in_string",
        "string_slash_whitespace_newline",
        "table_names",
    ],
)
def test_load_from_file_object(example_name: str) -> None:
    with open(
        os.path.join(os.path.dirname(__file__), "examples", example_name + ".toml"),
        encoding="utf-8",
    ) as fp:
        assert isinstance(load(fp), TOMLDocument)


@pytest.mark.parametrize("example_name", ["0.5.0", "pyproject", "table_names"])
def test_parsed_document_are_properly_json_representable(
    example: Callable[[str], str], json_example: Callable[[str], str], example_name: str
) -> None:
    doc = json.loads(json.dumps(parse(example(example_name)), default=json_serial))
    json_doc = json.loads(json_example(example_name))

    assert doc == json_doc


@pytest.mark.parametrize(
    "example_name,error",
    [
        ("section_with_trailing_characters", UnexpectedCharError),
        ("key_value_with_trailing_chars", UnexpectedCharError),
        ("array_with_invalid_chars", UnexpectedCharError),
        ("invalid_number", InvalidNumberError),
        ("invalid_date", InvalidDateError),
        ("invalid_time", InvalidTimeError),
        ("invalid_datetime", InvalidDateTimeError),
        ("trailing_comma", UnexpectedCharError),
        ("newline_in_singleline_string", InvalidControlChar),
        ("string_slash_whitespace_char", InvalidCharInStringError),
        ("array_no_comma", UnexpectedCharError),
        ("array_duplicate_comma", UnexpectedCharError),
        ("array_leading_comma", UnexpectedCharError),
        ("inline_table_no_comma", UnexpectedCharError),
        ("inline_table_duplicate_comma", UnexpectedCharError),
        ("inline_table_leading_comma", UnexpectedCharError),
    ],
)
def test_parse_raises_errors_for_invalid_toml_files(
    invalid_example: Callable[[str], str], error: type[Exception], example_name: str
) -> None:
    with pytest.raises(error):
        parse(invalid_example(example_name))


@pytest.mark.parametrize(
    "example_name",
    [
        "example",
        "fruit",
        "hard",
        "sections_with_same_start",
        "pyproject",
        "0.5.0",
        "test",
        "table_names",
    ],
)
def test_original_string_and_dumped_string_are_equal(
    example: Callable[[str], str], example_name: str
) -> None:
    content = example(example_name)
    parsed = parse(content)

    assert content == dumps(parsed)


def test_a_raw_dict_can_be_dumped() -> None:
    s = dumps({"foo": "bar"})

    assert s == 'foo = "bar"\n'


def test_mapping_types_can_be_dumped() -> None:
    x = MappingProxyType({"foo": "bar"})
    assert dumps(x) == 'foo = "bar"\n'


def test_dumps_wrapper_delegating_as_string_preserves_layout() -> None:
    """Mapping-like wrappers around a parsed document dump it verbatim (#482)."""

    class DocumentWrapper:
        """Bare-bones stand-in for wrappers such as dotty_dict's Dotty."""

        def __init__(self, document: TOMLDocument) -> None:
            self._document = document

        def __getitem__(self, key: str) -> Any:
            return self._document[key]

        def __getattr__(self, name: str) -> Any:
            return getattr(self._document, name)

    content = '[tool.a]\nx = 1\n\n[project]\nname = "demo"\n\n[tool.b]\ny = 2\n'
    assert dumps(DocumentWrapper(parse(content))) == content  # type: ignore[arg-type]


def test_parsed_document_can_be_dumped_with_sorted_keys() -> None:
    doc = loads('zzz = 1\naaa = "foo"')

    assert dumps(doc, sort_keys=True) == 'aaa = "foo"\nzzz = 1\n'


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("[t]\nz=2\na=1", "[t]\na=1\nz=2\n"),
        ("[[t]]\nz=2\na=1 # note", "[[t]]\na=1 # note\nz=2\n"),
        ("[t]\r\nz=2\r\na=1  ", "[t]\r\na=1  \r\nz=2\r\n"),
        (
            "[[t]]\n[t.z]\nx=2\n[t.a]\ny=1 # note",
            "[[t]]\n[t.a]\ny=1 # note\n[t.z]\nx=2\n",
        ),
        (
            "[[t]]\n[t.z]\nx=2\n[t.a]\n# note",
            "[[t]]\n[t.a]\n# note\n[t.z]\nx=2\n",
        ),
    ],
)
def test_sorted_keys_separate_moved_final_line(source: str, expected: str) -> None:
    doc = loads(source)
    result = dumps(doc, sort_keys=True)
    assert result == expected
    assert loads(result).unwrap() == doc.unwrap()
    assert dumps(doc) == source


def test_dumps_with_sorted_keys_recurses_into_a_parsed_document() -> None:
    # sort_keys used to sort only the top level of a parsed document, leaving
    # nested tables, inline tables and arrays of tables in their original
    # order (#614); the same option on a plain dict already sorted recursively.
    doc = loads(
        "[zeta]\nb = 2\na = 1\n\n"
        "[alpha]\ninl = { z = 1, a = 2 }\n\n"
        "[[items]]\nz = 1\na = 2\n"
    )
    original = dumps(doc)

    assert dumps(doc, sort_keys=True) == (
        "[[items]]\na = 2\nz = 1\n\n"
        "[alpha]\ninl = { a = 2, z = 1 }\n\n"
        "[zeta]\na = 1\nb = 2\n\n"
    )
    # A scalar keeps its place before a sub-table section it precedes, so the
    # sorted output stays valid TOML rather than folding the key into the table.
    nested = loads("[t]\nz = 1\n[t.sub]\nx = 1\n")
    assert dumps(nested, sort_keys=True) == "[t]\nz = 1\n[t.sub]\nx = 1\n"

    # Dumping with sorted keys must not mutate the document.
    assert dumps(doc) == original


def test_dumps_with_sorted_keys_sorts_inline_tables_inside_arrays() -> None:
    # sort_keys must reach inline tables nested inside an ordinary array, not
    # just tables, inline tables and arrays of tables, while keeping the
    # array's element ORDER (a list is ordered data, not a key set). And
    # reordering a tight inline table's keys must not leave a stray separator
    # space on the new first key (#617 review).
    doc = loads(
        """\
arr = [{z = 2, a = 1}, {y = 3, b = 4}]
mix = [1, {n = 1, m = 2}, "s"]
"""
    )
    original = dumps(doc)

    assert dumps(doc, sort_keys=True) == (
        """\
arr = [{a = 1, z = 2}, {b = 4, y = 3}]
mix = [1, {m = 2, n = 1}, "s"]
"""
    )
    # A tight inline table keeps its compact spacing after sorting -- the
    # reordered first key must not gain a leading separator space.
    assert (
        dumps(
            loads("""\
t = {z=2, a=1}
"""),
            sort_keys=True,
        )
        == """\
t = {a=1, z=2}
"""
    )

    # Sorting must not mutate the document.
    assert dumps(doc) == original


def test_dumps_weird_object() -> None:
    with pytest.raises(TypeError):
        dumps(object())  # type: ignore[arg-type]


def test_dump_tuple_value_as_array() -> None:
    x: dict[str, Any] = {"foo": (1, 2)}
    assert dumps(x) == "foo = [1, 2]\n"

    x = {"foo": ({"a": 1}, {"a": 2})}
    assert dumps(x) == "[[foo]]\na = 1\n\n[[foo]]\na = 2\n"


def test_dump_to_file_object() -> None:
    doc = {"foo": "bar"}
    fp = io.StringIO()
    dump(doc, fp)
    assert fp.getvalue() == 'foo = "bar"\n'


def test_dump_nested_dotted_table() -> None:
    a: Any = tomlkit.parse("a.b.c.d='e'")["a"]
    assert a == {"b": {"c": {"d": "e"}}}
    assert dumps(a) == "b.c.d='e'"


def test_integer() -> None:
    i = tomlkit.integer("34")

    assert isinstance(i, Integer)


def test_float() -> None:
    i = tomlkit.float_("34.56")

    assert isinstance(i, Float)


def test_boolean() -> None:
    i = tomlkit.boolean("true")

    assert isinstance(i, Bool)


def test_date() -> None:
    dt = tomlkit.date("1979-05-13")

    assert isinstance(dt, Date)

    with pytest.raises(ValueError):
        tomlkit.date("12:34:56")


@pytest.mark.parametrize(
    "raw",
    [
        "1979-05-13T12:34:56",
        "1979-05-13T12:34:56Z",
        "1979-05-13T12:34:56+02:00",
    ],
)
def test_date_rejects_datetime_strings(raw: str) -> None:
    with pytest.raises(ValueError, match=r"date\(\) only accepts date strings"):
        tomlkit.date(raw)


def test_time() -> None:
    dt = tomlkit.time("12:34:56")

    assert isinstance(dt, Time)

    with pytest.raises(ValueError):
        tomlkit.time("1979-05-13")


def test_datetime() -> None:
    dt = tomlkit.datetime("1979-05-13T12:34:56")

    assert isinstance(dt, DateTime)

    with pytest.raises(ValueError):
        tomlkit.time("1979-05-13")


def test_comment_single_line() -> None:
    doc = tomlkit.document()
    doc.add(tomlkit.comment("a comment"))
    assert doc.as_string() == "# a comment\n"


def test_comment_multiline_is_valid_toml() -> None:
    """A multiline comment prefixes every line so the output re-parses (#449)."""
    doc = tomlkit.document()
    doc.add(tomlkit.comment("line one\nline two\n\nline four"))
    rendered = doc.as_string()
    assert rendered == "# line one\n# line two\n#\n# line four\n"
    # The rendered document must round-trip.
    assert parse(rendered).as_string() == rendered


@pytest.mark.parametrize(
    "character", [chr(code) for code in range(32) if code not in (9, 10, 13)] + ["\x7f"]
)
@pytest.mark.parametrize("kind", ["standalone", "item", "array"])
def test_comments_reject_control_characters(character: str, kind: str) -> None:
    doc = parse("value = 1 # original\nvalues = [1]\n")
    original = doc.as_string()
    text = f"before{character}after"

    with pytest.raises(ValueError, match="Comment cannot contain"):
        if kind == "standalone":
            doc.add(tomlkit.comment(text))
        elif kind == "item":
            doc["value"].comment(text)
        else:
            doc["values"].add_line(2, comment=text)

    assert doc.as_string() == original
    assert doc.unwrap() == {"value": 1, "values": [1]}


@pytest.mark.parametrize("text", ["before\rafter", "before\r", "before\r\r\nafter"])
def test_comment_rejects_bare_carriage_return(text: str) -> None:
    with pytest.raises(ValueError, match="Comment cannot contain"):
        tomlkit.comment(text)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_comment_preserves_valid_line_endings(newline: str) -> None:
    doc = tomlkit.document()
    doc.add(tomlkit.comment(f"one{newline}two{newline}"))
    rendered = f"# one{newline}# two{newline}#\n"
    assert doc.as_string() == rendered
    assert parse(rendered).as_string() == rendered


def test_comment_apis_preserve_tabs_and_unicode() -> None:
    text = "tab\tunicode \u00e9 \u0085 \u2028"
    doc = parse("value = 1\nvalues = []\n")
    doc.add(tomlkit.comment(text))
    doc["value"].comment(text)
    doc["values"].add_line(2, comment=text)
    rendered = doc.as_string()
    assert rendered.count(text) == 3
    assert parse(rendered).as_string() == rendered
    assert parse(rendered).unwrap() == {"value": 1, "values": [2]}


@pytest.mark.parametrize("surrogate", ["\ud800", "\udfff", "before\udc00after"])
def test_generated_text_rejects_unpaired_surrogates(surrogate: str) -> None:
    """A lone surrogate is not a Unicode scalar and cannot be written as UTF-8.

    The parser already rejects surrogate ``\\u`` escapes; the generation APIs
    must not silently emit text that no UTF-8 writer can encode.
    """
    doc = parse("value = 1\nvalues = [1]\n")
    original = doc.as_string()

    with pytest.raises(ValueError, match="surrogate"):
        dumps({"a": surrogate})
    with pytest.raises(ValueError, match="surrogate"):
        dumps({surrogate: 1})
    with pytest.raises(ValueError, match="surrogate"):
        tomlkit.string(surrogate)
    with pytest.raises(ValueError, match="surrogate"):
        tomlkit.string(surrogate, literal=True)
    with pytest.raises(ValueError, match="surrogate"):
        tomlkit.string(surrogate, multiline=True)
    with pytest.raises(ValueError, match="surrogate"):
        tomlkit.comment(surrogate)
    with pytest.raises(ValueError, match="surrogate"):
        doc["value"].comment(surrogate)
    with pytest.raises(ValueError, match="surrogate"):
        doc["values"].add_line(2, comment=surrogate)
    with pytest.raises(ValueError, match="surrogate"):
        doc["new"] = surrogate
    with pytest.raises(ValueError, match="surrogate"):
        doc[surrogate] = 1

    assert doc.as_string() == original


def test_generated_text_accepts_astral_plane_characters() -> None:
    rendered = dumps({"emoji": "\U0001f600", "\U0001f600": 1})
    assert parse(rendered).unwrap() == {"emoji": "\U0001f600", "\U0001f600": 1}
    rendered.encode("utf-8")


def test_array() -> None:
    a = tomlkit.array()

    assert isinstance(a, Array)

    a = tomlkit.array("[1,2, 3]")

    assert isinstance(a, Array)


def test_table() -> None:
    t = tomlkit.table()

    assert isinstance(t, Table)


def test_inline_table() -> None:
    t = tomlkit.inline_table()

    assert isinstance(t, InlineTable)


def test_aot() -> None:
    t = tomlkit.aot()

    assert isinstance(t, AoT)


def test_key() -> None:
    k = tomlkit.key("foo")

    assert isinstance(k, Key)


def test_key_value() -> None:
    k, i = tomlkit.key_value("foo = 12")

    assert isinstance(k, Key)
    assert isinstance(i, Integer)


@pytest.mark.parametrize(
    "src",
    ["foo = 12", "foo = 12\n", "  foo = 12", "foo = 12   ", "foo = 12  # comment\n"],
)
def test_key_value_allows_trailing_whitespace_and_comment(src: str) -> None:
    k, i = tomlkit.key_value(src)

    assert k.key == "foo"
    assert i == 12


@pytest.mark.parametrize(
    "src",
    [
        "foo = 12 junk",
        "foo = 12 = 13",
        "foo = 12]]]",
    ],
)
def test_key_value_raises_on_trailing_chars(src: str) -> None:
    # parse() rejects each of these; key_value() must agree.
    with pytest.raises(UnexpectedCharError):
        parse(src)

    with pytest.raises(UnexpectedCharError):
        tomlkit.key_value(src)


def test_key_value_raises_on_a_second_pair() -> None:
    # Two pairs are a valid document, but key_value() parses a single pair,
    # so the second one is trailing input rather than a silently dropped value.
    assert dict(parse("foo = 12\nbar = 13")) == {"foo": 12, "bar": 13}

    with pytest.raises(UnexpectedCharError):
        tomlkit.key_value("foo = 12\nbar = 13")


def test_key_value_raises_on_invalid_example(
    invalid_example: Callable[[str], str],
) -> None:
    with pytest.raises(UnexpectedCharError):
        tomlkit.key_value(invalid_example("key_value_with_trailing_chars"))


def test_string() -> None:
    s = tomlkit.string('foo "')

    assert s.value == 'foo "'
    assert s.as_string() == '"foo \\""'


def test_item_dict_to_table() -> None:
    t = tomlkit.item({"foo": {"bar": "baz"}})

    assert t.value == {"foo": {"bar": "baz"}}
    assert (
        t.as_string()
        == """[foo]
bar = "baz"
"""
    )


def test_item_mixed_aray() -> None:
    example = [{"a": 3}, "b", 42]
    expected = '[{a = 3}, "b", 42]'
    t = tomlkit.item(example)
    assert t.as_string().strip() == expected
    assert dumps({"x": {"y": example}}).strip() == "[x]\ny = " + expected


def test_item_inline_table_preserves_key_order() -> None:
    # Inline tables cannot capture following keys, so their key order must be
    # preserved under the default sort_keys=False, even when a value is itself
    # a dict/table (#546).
    assert (
        tomlkit.item([[{"a": {"x": 1}, "b": 2}]]).as_string().strip()
        == "[[{a = {x = 1}, b = 2}]]"
    )

    # Arrays of tables still render dict-valued keys last to avoid them
    # capturing the following keys.
    assert (
        tomlkit.item([{"a": {"x": 1}, "b": 2}]).as_string() == "b = 2\n\n[a]\nx = 1\n"
    )

    # Sorting is purely alphabetical when explicitly requested: inline tables
    # have no capture concern, so dict-valued keys are not forced last.
    assert (
        tomlkit.item([{"b": 2, "a": {"x": 1}}, "s"], _sort_keys=True).as_string()
        == '[{a = {x = 1}, b = 2}, "s"]'
    )


def test_build_super_table() -> None:
    doc = tomlkit.document()
    table = tomlkit.table(True)
    table.add("bar", {"x": 1})
    doc.add("foo", table)
    assert doc.as_string() == "[foo.bar]\nx = 1\n"


def test_add_dotted_key() -> None:
    doc = tomlkit.document()
    doc.add(tomlkit.key(["foo", "bar"]), 1)
    assert doc.as_string() == "foo.bar = 1\n"

    table = tomlkit.table()
    table.add(tomlkit.key(["foo", "bar"]), 1)
    assert table.as_string() == "foo.bar = 1\n"


def test_key_with_single_element_list_is_a_single_key() -> None:
    # Regression test for
    # https://github.com/python-poetry/tomlkit/issues/430: a one-element key
    # list should behave like a plain key, not a single-element dotted key.
    doc = tomlkit.document()
    doc.append(tomlkit.key(["foo"]), "value")
    assert "foo" in doc
    assert doc["foo"] == "value"
    assert doc.as_string() == 'foo = "value"\n'

    # Multi-element key lists are still dotted keys.
    doc = tomlkit.document()
    doc.add(tomlkit.key(["foo", "bar"]), 1)
    assert doc.as_string() == "foo.bar = 1\n"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("true", True),
        ("false", False),
    ],
)
def test_value_parses_boolean(raw: str, expected: bool) -> None:
    parsed = tomlkit.value(raw)
    assert parsed == expected  # type: ignore[comparison-overlap]


@pytest.mark.parametrize(
    "raw", ["t", "f", "tru", "fals", "test", "friend", "truthy", "falsify"]
)
def test_value_rejects_values_looking_like_bool_at_start(raw: str) -> None:
    """Reproduces https://github.com/sdispater/tomlkit/issues/165"""
    with pytest.raises(tomlkit.exceptions.ParseError):
        tomlkit.value(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "truee",
        "truely",
        "true-thoughts",
        "true_hip_hop",
    ],
)
def test_value_rejects_values_having_true_prefix(raw: str) -> None:
    """Values that have ``true`` or ``false`` as prefix but then have additional chars are rejected."""
    with pytest.raises(tomlkit.exceptions.ParseError):
        tomlkit.value(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "falsee",
        "falsely",
        "false-ideas",
        "false_prophet",
    ],
)
def test_value_rejects_values_having_false_prefix(raw: str) -> None:
    """Values that have ``true`` or ``false`` as prefix but then have additional chars are rejected."""
    with pytest.raises(tomlkit.exceptions.ParseError):
        tomlkit.value(raw)


@pytest.mark.parametrize(
    "raw",
    [
        '"foo"1.2',
        "truefalse",
        "1.0false",
        "100true",
        "truetrue",
        "falsefalse",
        "1.2.3.4",
        "[][]",
        "{a=[][]}[]",
        "true[]",
        "false{a=1}",
    ],
)
def test_value_rejects_values_with_appendage(raw: str) -> None:
    """Values that appear valid at the beginning but leave chars unparsed are rejected."""
    with pytest.raises(tomlkit.exceptions.ParseError):
        tomlkit.value(raw)


def test_parse_many_dotted_keys_with_shared_prefix() -> None:
    """Each dotted key adds a fragment to the same out-of-order key; parsing
    validates incrementally instead of re-merging every fragment (#479)."""
    content = "\n".join(f"a.b.c.key{i} = {i}" for i in range(200)) + "\n"
    doc = parse(content)
    assert doc["a"]["b"]["c"]["key0"] == 0
    assert doc["a"]["b"]["c"]["key199"] == 199
    assert doc.as_string() == content


@pytest.mark.parametrize(
    "content",
    [
        "[a]\nb.c = 1\n[q]\nx = 1\n[a]\nb.c = 2",
        "[t.a]\nk = 1\n[u]\nz = 1\n[t.a]\nk = 2",
    ],
)
def test_parse_rejects_collisions_across_out_of_order_fragments(
    content: str,
) -> None:
    """Key collisions between out-of-order table parts still fail at parse
    time with the incremental validation (#479)."""
    with pytest.raises(tomlkit.exceptions.ParseError):
        parse(content)


def test_create_super_table_with_table() -> None:
    data = {"foo": {"bar": {"a": 1}}}
    assert dumps(data) == "[foo.bar]\na = 1\n"


def test_create_super_table_with_aot() -> None:
    data = {"foo": {"bar": [{"a": 1}]}}
    assert dumps(data) == "[[foo.bar]]\na = 1\n"


@pytest.mark.parametrize(
    "kwargs, example, expected",
    [
        ({}, "My\nString", '"My\\nString"'),
        ({"escape": False}, "My String\t", '"My String\t"'),
        ({"literal": True}, "My String\t", "'My String\t'"),
        ({"escape": True, "literal": True}, "My String\t", "'My String\t'"),
        ({}, "My String\u0001", '"My String\\u0001"'),
        ({}, "My String\u000b", '"My String\\u000b"'),
        ({}, "My String\x08", '"My String\\b"'),
        ({}, "My String\x0c", '"My String\\f"'),
        ({}, "My String\x01", '"My String\\u0001"'),
        ({}, "My String\x06", '"My String\\u0006"'),
        ({}, "My String\x12", '"My String\\u0012"'),
        ({}, "My String\x7f", '"My String\\u007f"'),
        ({"escape": False}, "My String\u0001", '"My String\u0001"'),
        ({"multiline": True}, "\nMy\nString\n", '"""\n\nMy\nString\n"""'),
        ({"multiline": True}, 'My"String', '"""My"String"""'),
        ({"multiline": True}, 'My""String', '"""My""String"""'),
        ({"multiline": True}, 'My"""String', '"""My""\\"String"""'),
        ({"multiline": True}, 'My""""String', '"""My""\\""String"""'),
        # a lone CR is a control char and is escaped, but a CRLF line ending is
        # left intact
        ({"multiline": True}, "My\rString", '"""My\\rString"""'),
        ({"multiline": True}, "My\r\nString", '"""My\r\nString"""'),
        (
            {"multiline": True},
            '"""My"""Str"""ing"""',
            '"""""\\"My""\\"Str""\\"ing""\\""""',
        ),
        ({"multiline": True, "literal": True}, "My\nString", "'''My\nString'''"),
        ({"multiline": True, "literal": True}, "My'String", "'''My'String'''"),
        ({"multiline": True, "literal": True}, "My\r\nString", "'''My\r\nString'''"),
        (
            {"literal": True},
            r"C:\Users\nodejs\templates",
            r"'C:\Users\nodejs\templates'",
        ),
        ({"literal": True}, r"<\i\c*\s*>", r"'<\i\c*\s*>'"),
        (
            {"multiline": True, "literal": True},
            r"I [dw]on't need \d{2} apples",
            r"'''I [dw]on't need \d{2} apples'''",
        ),
    ],
)
def test_create_string(kwargs: dict[str, Any], example: str, expected: str) -> None:
    value = tomlkit.string(example, **kwargs)
    assert value.as_string() == expected


@pytest.mark.parametrize(
    "kwargs, example",
    [
        ({"multiline": True}, "\n"),
        ({"multiline": True}, "\nMy\nString\n"),
        ({"multiline": True}, "\r\nMy\nString"),
        ({"multiline": True, "literal": True}, "\nMy\nString"),
        ({"multiline": True, "literal": True}, "\r\nMy\nString"),
    ],
)
def test_create_multiline_string_with_leading_newline_round_trips(
    kwargs: dict[str, Any], example: str
) -> None:
    """A multiline string whose value starts with a newline must survive a
    round-trip. The parser trims a newline immediately following the opening
    delimiter, so the rendered form has to account for it (otherwise the
    leading newline is silently dropped when the output is parsed again).
    """
    value = tomlkit.string(example, **kwargs)
    assert str(value) == example
    reparsed = parse(f"k = {value.as_string()}\n")["k"]
    assert str(reparsed) == example


@pytest.mark.parametrize(
    "kwargs, example",
    [
        ({"literal": True}, "My'String"),
        ({"literal": True}, "My\nString"),
        ({"literal": True}, "My\r\nString"),
        ({"literal": True}, "My\bString"),
        ({"literal": True}, "My\x08String"),
        ({"literal": True}, "My\x0cString"),
        ({"literal": True}, "My\x7fString"),
        ({"multiline": True, "literal": True}, "My'''String"),
        # a lone CR cannot be represented in a multiline literal string
        ({"multiline": True, "literal": True}, "My\rString"),
        ({"multiline": True, "literal": True}, "My\r\nMy\rString"),
    ],
)
def test_create_string_with_invalid_characters(
    kwargs: dict[str, Any], example: str
) -> None:
    with pytest.raises(InvalidStringError):
        tomlkit.string(example, **kwargs)


def test_parse_empty_quoted_table_name() -> None:
    content = "['']\nx = 1\n"
    parsed = loads(content)
    assert parsed == {"": {"x": 1}}
    assert dumps(parsed) == content


@pytest.mark.parametrize(
    "payload",
    [
        "x = " + "[" * 500 + "1" + "]" * 500,
        "x = " + "{a = " * 500 + "1" + "}" * 500,
        "x = " + "[{a = " * 500 + "1" + "}]" * 500,
        ".".join(["a"] * 500) + " = 1",
        "[" + ".".join(["a"] * 500) + "]\nx = 1",
        "[[" + ".".join(["a"] * 500) + "]]\nx = 1",
    ],
)
def test_parse_rejects_deeply_nested_documents(payload: str) -> None:
    """Nesting beyond the depth limit raises ParseError, not RecursionError."""
    with pytest.raises(tomlkit.exceptions.ParseError):
        parse(payload)


def test_parse_accepts_nesting_at_the_depth_limit() -> None:
    depth = Parser.MAX_NESTING_DEPTH
    array = "x = " + "[" * depth + "1" + "]" * depth
    assert parse(array).as_string() == array
    dotted = ".".join(["a"] * depth) + " = 1"
    assert parse(dotted).as_string() == dotted


@pytest.mark.parametrize(
    "raw",
    [
        "0",
        "42",
        "1_000",
        "5_349_221",
        "+1_000",
        "-1_000",
        "0xdead_beef",
        "0xDEAD_BEEF",
        "0o7_7",
        "0b1_0",
    ],
)
def test_integer_preserves_grouping_underscores(raw: str) -> None:
    assert tomlkit.integer(raw).as_string() == raw
    assert int(tomlkit.integer(raw)) == int(raw, 0)


@pytest.mark.parametrize("raw", ["1_000", "0xdead_beef", "+1_000", "0o7_7"])
def test_integer_emission_matches_parse(raw: str) -> None:
    doc = tomlkit.document()
    doc["n"] = tomlkit.integer(raw)
    assert tomlkit.dumps(doc) == f"n = {raw}\n"
    # the emission path agrees with the parse path on the same literal
    assert (
        tomlkit.integer(raw).as_string()
        == tomlkit.parse(f"n = {raw}\n")["n"].as_string()
    )


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc",
        "_100",
        "100_",
        "1__000",
        "01_2",
        "0x_1",
        "0X1",  # the parser only accepts a lowercase prefix
        "+0x1",  # hex/oct/bin take no sign
        "-0o7",
        " 1",
        "1 ",
        "1.0",
        "1e3",
    ],
)
def test_integer_rejects_invalid_strings(raw: str) -> None:
    with pytest.raises(ValueError):
        tomlkit.integer(raw)


def test_integer_from_int_unchanged() -> None:
    assert tomlkit.integer(1000).as_string() == "1000"
    assert int(tomlkit.integer(1000)) == 1000


def test_parse_dotted_key_with_subsequent_key_at_nesting_limit() -> None:
    """Issue #714: dotted key at nesting limit with subsequent key parses without RecursionError."""
    depth = Parser.MAX_NESTING_DEPTH
    key = ".".join(["a"] * depth)

    # Document root
    doc_root = tomlkit.parse(f"{key} = 1\na.b = 2\n")
    assert doc_root["a"]["b"] == 2

    # Inside table
    doc_table = tomlkit.parse(f"[t]\n{key} = 1\na.b = 2\n")
    assert doc_table["t"]["a"]["b"] == 2


def test_parse_bytes_invalid_utf8_raises() -> None:
    data = b'a = "\xff"\n'
    with pytest.raises(UnicodeDecodeError):
        parse(data)

    with pytest.raises(UnicodeDecodeError):
        loads(data)

    with pytest.raises(UnicodeDecodeError):
        load(io.BytesIO(data))


def test_parse_bytes_valid_utf8() -> None:
    data = b'a = "\xc3\xa9"\n'
    doc = parse(data)
    assert doc["a"] == "\xe9"
    assert loads(data)["a"] == "\xe9"
    assert load(io.BytesIO(data))["a"] == "\xe9"
