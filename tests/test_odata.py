import pytest

from sccm_mcp.client.odata import (
    Contains,
    Entity,
    Eq,
    StartsWith,
    build_params,
    entity_key_path,
    quote_string,
    validate_collection_id,
)
from sccm_mcp.errors import ValidationFailure

E = Entity(
    "wmi/SMS_R_System", frozenset({"Name", "ResourceId", "Client"}), expandable=frozenset({"X"})
)


def test_basic_filter_select_top() -> None:
    p = build_params(
        E, select=["Name"], where=[StartsWith("Name", "PC-01"), Eq("Client", 1)], top=10, skip=20
    )
    assert p == {
        "$select": "Name",
        "$filter": "startswith(Name,'PC-01') eq true and Client eq 1",
        "$top": "10",
        "$skip": "20",
    }


def test_contains_and_bool() -> None:
    assert build_params(E, where=[Contains("Name", "abc"), Eq("Client", True)])["$filter"] == (
        "contains(Name,'abc') eq true and Client eq true"
    )


@pytest.mark.parametrize(
    "payload",
    [
        "x' or Name ne '",
        "x') or (1 eq 1",
        "x'; DROP",
        "a\u2019 or 1 eq 1",
        "x' eq true or startswith(Name,'",
        "name\n",
        "a/b",
        "a*",
        "",
        "x" * 129,
    ],
)
def test_injection_attempts_rejected(payload: str) -> None:
    for clause in (Eq("Name", payload), StartsWith("Name", payload), Contains("Name", payload)):
        with pytest.raises(ValidationFailure):
            build_params(E, where=[clause])


def test_quote_doubling_defence_in_depth() -> None:
    assert quote_string("O-Brien") == "'O-Brien'"
    assert quote_string("Visual C++ 2015 (x64)") == "'Visual C++ 2015 (x64)'"


@pytest.mark.parametrize("name", ["Name eq 1 or 1", "Name)", "Evil", "name", "$x", ""])
def test_field_allow_list(name: str) -> None:
    with pytest.raises(ValidationFailure):
        build_params(E, where=[Eq(name, 1)])
    with pytest.raises(ValidationFailure):
        build_params(E, select=[name])


def test_top_is_capped() -> None:
    with pytest.raises(ValidationFailure):
        build_params(E, top=201)
    with pytest.raises(ValidationFailure):
        build_params(E, top=0)
    assert build_params(E, top=5, max_top=5)["$top"] == "5"


def test_expand_allow_list() -> None:
    assert build_params(E, expand=["X"])["$expand"] == "X"
    with pytest.raises(ValidationFailure):
        build_params(E, expand=["Secret"])


@pytest.mark.parametrize("bad", [0, -1, 2**31, True])
def test_key_validation(bad: int) -> None:
    with pytest.raises(ValidationFailure):
        entity_key_path(E, bad)


def test_key_path() -> None:
    assert entity_key_path(E, 16777219) == "wmi/SMS_R_System(16777219)"


def test_collection_id() -> None:
    assert validate_collection_id("SMS00001") == "SMS00001"
    for bad in ("SMS0001", "SMS00001' or 1 eq 1", "sms-0001"):
        with pytest.raises(ValidationFailure):
            validate_collection_id(bad)


def test_backslash_is_doubled_for_wql() -> None:
    assert quote_string("DOM\\user") == "'DOM\\\\user'"
