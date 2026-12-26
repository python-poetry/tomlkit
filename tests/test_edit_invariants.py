"""Random documents and random edits, checked against ``tomllib`` and a plain dict.

For small documents of tables, arrays of tables and dotted keys, in any order:

* ``parse()`` accepts what ``tomllib`` accepts, reads the same values and ``dumps()``
  gives the same text back;
* after an edit, ``dumps()`` is valid TOML that reads as the same edit made on a plain
  ``dict``. How the edited text looks is not checked.

``KNOWN_BUGS`` has small examples where this is still broken. The random test leaves out
the shapes that hit them often: see ``has_split_array_of_tables`` and
``hits_known_bug``. Once a fix makes them pass, remove the examples and, when
the whole shape works, the exclusion too.
"""

from __future__ import annotations

import json
import random
import re
import sys

from collections.abc import Iterator
from typing import Any

import pytest

import tomlkit

from tomlkit.exceptions import TOMLKitError


if sys.version_info >= (3, 11):
    import tomllib
else:
    # pytest depends on tomli for these versions.
    import tomli as tomllib

KEYS = "abcd"
VALUES = ("1", "'x'", "true", "[1, 2]", "[]", "{x = 1}", "{}")

Path = tuple[Any, ...]
Edit = tuple[str, Path, Any]


def random_document(rng: random.Random, dotted_keys: bool = True) -> str:
    """A few tables and arrays of tables in any order. Not always valid TOML."""

    def path(max_length: int) -> str:
        return ".".join(rng.choices(KEYS, k=rng.randint(1, max_length)))

    def body() -> list[str]:
        length = 2 if dotted_keys else 1
        return [
            f"{path(length)} = {rng.choice(VALUES)}" for _ in range(rng.randint(0, 2))
        ]

    lines = body()
    for _ in range(rng.randint(1, 5)):
        header = path(3)
        lines.append(f"[[{header}]]" if rng.random() < 0.3 else f"[{header}]")
        lines += body()
    return "\n".join(lines) + "\n"


def walk(value: Any, path: Path = ()) -> Iterator[tuple[Path, Any]]:
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk(child, (*path, index))


def random_edit(rng: random.Random, plain: dict[str, Any]) -> Edit | None:
    nodes = list(walk(plain))
    action = rng.choice(("delete", "set", "add value", "add table"))
    if action == "delete":
        targets = [path for path, _ in nodes if path]
    elif action == "set":
        # A table inside an array of tables can only be replaced by another table.
        targets = [
            path
            for path, value in nodes
            if path and not (isinstance(path[-1], int) and isinstance(value, dict))
        ]
    else:
        targets = [
            (*path, "new")
            for path, value in nodes
            if isinstance(value, dict) and "new" not in value
        ]
    if not targets:
        return None
    path = rng.choice(targets)
    return action, path[:-1], path[-1]


def apply(document: Any, edit: Edit) -> None:
    action, path, key = edit
    for part in path:
        document = document[part]
    if action == "delete":
        del document[key]
    else:
        document[key] = {"z": 1} if action == "add table" else 99


def as_json(value: Any) -> str:
    """Unlike ``==``, tells ``true`` from ``1``. The order of keys does not matter."""
    return json.dumps(value, sort_keys=True)


def check_parse(source: str) -> tomlkit.TOMLDocument:
    document = tomlkit.parse(source)
    assert as_json(document.unwrap()) == as_json(tomllib.loads(source))
    assert tomlkit.dumps(document) == source
    return document


def check_edit(source: str, document: Any, plain: dict[str, Any], edit: Edit) -> bool:
    """Make the edit on both and compare what is written with the plain dict.

    Returns whether the text still has every table: ``[a.b]`` alone leaves nothing to
    write for ``a`` once ``b`` is deleted. A table with a header in ``source`` has to stay.
    """
    headers = re.findall(r"^\[+([\w.]+)\]", source, re.MULTILINE)
    apply(plain, edit)
    apply(document, edit)
    written = tomllib.loads(tomlkit.dumps(document))
    if as_json(written) == as_json(plain):
        return True
    action, path, _ = edit
    if action == "delete":
        expected = json.loads(json.dumps(plain))
        for length in range(len(path), 0, -1):
            parent = expected
            for part in path[: length - 1]:
                parent = parent[part]
            if not isinstance(path[length - 1], str) or parent[path[length - 1]] != {}:
                break
            if (
                ".".join(part for part in path[:length] if isinstance(part, str))
                in headers
            ):
                break
            del parent[path[length - 1]]
            if as_json(written) == as_json(expected):
                return False
    assert as_json(written) == as_json(plain)
    return True


def dotted_key_tables(source: str) -> set[tuple[str, ...]]:
    """The tables that only exist through a dotted key, like ``a`` in ``a.b = 1``."""
    tables = set()
    header: tuple[str, ...] = ()
    for line in source.splitlines():
        if line.startswith("["):
            header = tuple(line.strip("[]").split("."))
        else:
            parts = tuple(line.partition(" = ")[0].split("."))
            tables |= {header + parts[:i] for i in range(1, len(parts))}
    return tables


def has_split_array_of_tables(source: str) -> bool:
    """Whether another table sits between two parts of one array of tables."""
    arrays: set[tuple[str, ...]] = set()
    left: set[tuple[str, ...]] = set()
    for brackets, header in re.findall(r"^(\[+)([\w.]+)\]", source, re.MULTILINE):
        path = tuple(header.split("."))
        if brackets == "[[":
            # A new element starts its own nested arrays of tables.
            below = {array for array in arrays if array[:-1][: len(path)] == path}
            arrays -= below
            left -= below
        inside = {array for array in arrays if path[: len(array)] == array}
        if inside & left:
            return True
        left |= arrays - inside
        if brackets == "[[":
            arrays.add(path)
    return False


def hits_known_bug(source: str, plain: dict[str, Any], edit: Edit) -> bool:
    action, path, key = edit
    if action == "add table":
        names = tuple(part for part in path if isinstance(part, str))
        return names in dotted_key_tables(source)
    if action == "delete" and isinstance(key, int) and len(path) > 1:
        array: Any = plain
        for part in path:
            array = array[part]
        return len(array) == 1 and isinstance(array[0], dict)
    return False


@pytest.mark.parametrize("dotted_keys", [False, True])
def test_random_edits(dotted_keys: bool) -> None:
    checked = 0
    for seed in range(2000):
        rng = random.Random(seed)
        source = random_document(rng, dotted_keys)
        try:
            plain = tomllib.loads(source)
        except tomllib.TOMLDecodeError:
            continue
        if has_split_array_of_tables(source):
            continue
        edits: list[Edit] = []
        try:
            document = check_parse(source)
            for _ in range(3):
                edit = random_edit(rng, plain)
                if edit is None or hits_known_bug(source, plain, edit):
                    continue
                edits.append(edit)
                checked += 1
                if not check_edit(source, document, plain, edit):
                    break
        except Exception as e:
            pytest.fail(f"seed {seed}: {e!r}\nedits: {edits}\ndocument:\n{source}")
    assert checked > 1000


# Not strict, so that a fix written before this file does not fail here. Remove the
# examples that pass (``pytest -rX`` lists them).
KNOWN_BUGS: dict[str, tuple[str, Edit | None]] = {
    "table added under a dotted key loses the parent header (#557)": (
        "[a]\nb.c = 1\n",
        ("add table", ("a", "b"), "new"),
    ),
    "table added under a dotted key clashes with a root key (#557)": (
        "b = 1\n[a]\nb.c = 1\n",
        ("add table", ("a", "b"), "new"),
    ),
    "table added under a dotted key takes over the next key (#556)": (
        "a.b = 1\nc = 2\n[d]\n",
        ("add table", ("a",), "new"),
    ),
    "emptied nested array of tables before its parent table (#690)": (
        "[[a.b]]\n[a]\n",
        ("delete", ("a", "b"), 0),
    ),
    "deleting a table also drops the header of its parent": (
        "[a.c.d]\n[a]\n[a.c]\n",
        ("delete", ("a",), "c"),
    ),
    "split array of tables is written back in another order": (
        "[[a]]\n[b]\n[a.c]\n",
        None,
    ),
    "split nested array of tables cannot be read (#577)": (
        "[[a.b]]\n[c]\n[a.b.c]\n",
        None,
    ),
    "replacing a table that is written in two parts": (
        "[a]\n[b]\n[a.c]\n[d]\n[a.c.e]\n",
        ("set", ("a",), "c"),
    ),
}


@pytest.mark.parametrize(
    "source, edit",
    [
        pytest.param(
            *case,
            id=name,
            marks=pytest.mark.xfail(
                raises=(AssertionError, tomllib.TOMLDecodeError, TOMLKitError),
            ),
        )
        for name, case in KNOWN_BUGS.items()
    ],
)
def test_known_bugs(source: str, edit: Edit | None) -> None:
    if edit is None:
        check_parse(source)
        return
    try:
        document = check_parse(source)
    except Exception as e:
        pytest.fail(f"broken before the edit: {e!r}")  # not the expected failure
    check_edit(source, document, tomllib.loads(source), edit)


@pytest.mark.xfail(raises=pytest.fail.Exception, reason="#745")
@pytest.mark.parametrize(
    "source",
    [
        "[a]\n[b]\n[a.c]\n[a]\n",
        "[a.b]\n[c]\n[a.d]\n[a.b]\n",
        "a.b = 1\n[a.c]\n[a]\n",
    ],
)
def test_known_invalid_documents(source: str) -> None:
    with pytest.raises(tomllib.TOMLDecodeError):
        tomllib.loads(source)
    with pytest.raises(TOMLKitError):
        tomlkit.parse(source)
