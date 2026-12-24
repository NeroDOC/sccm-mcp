"""add/remove collection members through the real tools (mocked HTTP)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError

from sccm_mcp.server import build_context, build_server
from tests.conftest import COLLECTION, DEVICE, call, make_settings

CID = COLLECTION["CollectionID"]
ARGS = {"collection_id": CID, "resource_ids": [DEVICE["ResourceId"]]}


def serve(tmp_path: Path, **kw: Any) -> Any:
    s = make_settings(
        enable_write=True,
        audit_log_path=tmp_path / "a.jsonl",
        allowed_collection_ids=[CID],
        **kw,
    )
    return build_server(s, ctx=build_context(s))


@pytest.fixture
def routes(api: respx.MockRouter) -> dict[str, Any]:
    state = {"member": False}

    def members(_: Any) -> Any:
        import httpx

        return httpx.Response(200, json={"value": [{"ResourceID": 1}] if state["member"] else []})

    def post(_: Any) -> Any:
        import httpx

        state["member"] = not state["member"]
        return httpx.Response(200, json={})

    def rules_response(_: Any) -> Any:
        import httpx

        rules: list[dict[str, Any]] = [
            {"@odata.type": "#AdminService.SMS_CollectionRuleIncludeCollection"}
        ]
        if state["member"]:
            rules.append(
                {
                    "@odata.type": "#AdminService.SMS_CollectionRuleDirect",
                    "ResourceID": DEVICE["ResourceId"],
                }
            )
        return httpx.Response(200, json={"value": [{"CollectionRules": rules}]})

    return {
        "state": state,
        "coll": api.get("/wmi/SMS_Collection").respond(json={"value": [COLLECTION]}),
        "deps": api.get("/wmi/SMS_CollectionDependencies").respond(
            json={
                "value": [
                    {
                        "SourceCollectionID": CID,
                        "DependentCollectionID": "P0100099",
                        "RelationshipType": 3,
                    }
                ]
            }
        ),
        "rules": api.get(f"/wmi/SMS_Collection('{CID}')/CollectionRules").mock(
            side_effect=rules_response
        ),
        "dev": api.get(url__regex=r".*SMS_R_System\(\d+\)").respond(json=DEVICE),
        "members": api.get("/wmi/SMS_FullCollectionMembership").mock(side_effect=members),
        "post": api.post(url__regex=r".*AdminService\.(Add|Delete)MembershipRule").mock(
            side_effect=post
        ),
    }


def urlpath(r: respx.Route) -> str:
    return str(r.calls.last.request.url.path)


async def test_add_flow_plan_then_apply(tmp_path: Path, routes: dict[str, Any]) -> None:
    mcp = serve(tmp_path)
    plan = await call(mcp, "add_collection_members", ARGS)
    assert plan["targets"] == [{"resource_id": DEVICE["ResourceId"], "name": "PC-0001"}]
    assert plan["confirmation_token"] and not routes["post"].called  # planning wrote nothing

    res = await call(
        mcp,
        "add_collection_members",
        {**ARGS, "confirmation_token": plan["confirmation_token"]},
    )
    assert res["applied"] and routes["post"].call_count == 1
    req = routes["post"].calls.last.request
    assert urlpath(routes["post"]).endswith(
        f"SMS_Collection('{CID}')/AdminService.AddMembershipRule"
    )
    assert json.loads(req.content) == {
        "collectionRule": {
            "@odata.type": "#AdminService.SMS_CollectionRuleDirect",
            "ResourceClassName": "SMS_R_System",
            "ResourceID": DEVICE["ResourceId"],
            "RuleName": "PC-0001",
        }
    }
    assert res["resulting_state"]["as_expected"] == [DEVICE["ResourceId"]]  # read back after POST


async def test_remove_uses_delete_action(tmp_path: Path, routes: dict[str, Any]) -> None:
    routes["state"]["member"] = True  # a direct rule exists
    mcp = serve(tmp_path)
    plan = await call(mcp, "remove_collection_members", ARGS)
    routes["post"].mock(side_effect=lambda _: httpx.Response(201, json={}))  # not re-evaluated
    res = await call(
        mcp,
        "remove_collection_members",
        {**ARGS, "confirmation_token": plan["confirmation_token"]},
    )
    assert urlpath(routes["post"]).endswith("AdminService.DeleteMembershipRule")
    assert res["resulting_state"]["not_yet"] == [DEVICE["ResourceId"]]
    assert f"refresh_collection on {CID}" in res["resulting_state"]["note"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda a: {**a, "confirm": True},  # no token
        lambda a: {**a, "confirmation_token": "forged.token"},
    ],
)
async def test_apply_refused_without_valid_confirmation(
    tmp_path: Path, routes: dict[str, Any], mutate: Callable[[dict[str, Any]], dict[str, Any]]
) -> None:
    mcp = serve(tmp_path)
    with pytest.raises(ToolError):
        await call(mcp, "add_collection_members", mutate(ARGS))
    assert not routes["post"].called


async def test_token_is_bound_to_parameters(tmp_path: Path, routes: dict[str, Any]) -> None:
    mcp = serve(tmp_path)
    plan = await call(mcp, "add_collection_members", ARGS)
    other = {**ARGS, "resource_ids": [16777220]}
    with pytest.raises(ToolError):
        await call(
            mcp,
            "add_collection_members",
            {**other, "confirmation_token": plan["confirmation_token"]},
        )
    assert not routes["post"].called


async def test_call_without_token_only_plans(tmp_path: Path, routes: dict[str, Any]) -> None:
    res = await call(serve(tmp_path), "add_collection_members", ARGS)
    assert res["status"] == "planned" and res["confirmation_token"] and not routes["post"].called


async def test_protected_collection_refused(
    tmp_path: Path, api: respx.MockRouter, routes: dict[str, Any]
) -> None:
    api.get("/wmi/SMS_Collection").respond(
        json={"value": [{**COLLECTION, "CollectionID": "SMS00001", "Name": "All Systems"}]}
    )
    s = make_settings(
        enable_write=True, enable_unverified=True, audit_log_path=tmp_path / "a.jsonl"
    )
    with pytest.raises(ToolError, match="protected"):
        await call(
            build_server(s, ctx=build_context(s)),
            "add_collection_members",
            {**ARGS, "collection_id": "SMS00001"},
        )


async def test_blast_radius_checked_before_lookups(tmp_path: Path, routes: dict[str, Any]) -> None:
    mcp = serve(tmp_path, max_targets=2)
    with pytest.raises(ToolError, match="limit is 2"):
        await call(mcp, "add_collection_members", {**ARGS, "resource_ids": [1, 2, 3]})
    assert not routes["coll"].called


async def test_user_collection_refused(tmp_path: Path, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Collection").respond(json={"value": [{**COLLECTION, "CollectionType": 1}]})
    with pytest.raises(ToolError, match="not a device collection"):
        await call(serve(tmp_path), "add_collection_members", ARGS)


async def test_tools_registered_only_with_write_tier(api: respx.MockRouter) -> None:
    s = make_settings()
    names = {t.name for t in await build_server(s, ctx=build_context(s)).list_tools()}
    write = {"add_collection_members", "remove_collection_members", "refresh_collection"}
    assert not write & names
    s = make_settings(enable_write=True)
    tools = {t.name: t for t in await build_server(s, ctx=build_context(s)).list_tools()}
    assert write <= set(tools) and "create_collection" not in tools  # create is unverified
    s = make_settings(enable_write=True, enable_unverified=True)
    names = {t.name for t in await build_server(s, ctx=build_context(s)).list_tools()}
    assert "create_collection" in names
    add_hint = tools["add_collection_members"].annotations
    remove_hint = tools["remove_collection_members"].annotations
    assert add_hint and add_hint.read_only_hint is False and add_hint.destructive_hint is False
    assert remove_hint and remove_hint.destructive_hint is True


async def test_remove_plan_refused_without_direct_rule(
    tmp_path: Path, routes: dict[str, Any]
) -> None:
    with pytest.raises(ToolError, match="No direct membership rule"):
        await call(serve(tmp_path), "remove_collection_members", ARGS)
    assert not routes["post"].called


async def test_add_plan_warns_about_existing_direct_rule(
    tmp_path: Path, routes: dict[str, Any]
) -> None:
    routes["state"]["member"] = True
    plan = await call(serve(tmp_path), "add_collection_members", ARGS)
    assert any("already has a direct rule" in w for w in plan["warnings"])


async def test_plan_warns_about_collections_that_exclude_this_one(
    tmp_path: Path, routes: dict[str, Any]
) -> None:
    routes["state"]["member"] = True  # the (mocked) membership read says the device is everywhere
    plan = await call(serve(tmp_path), "add_collection_members", ARGS)
    assert any("excludes this collection" in w and "will leave it" in w for w in plan["warnings"])
    plan = await call(serve(tmp_path), "remove_collection_members", ARGS)
    assert any(
        "excludes this collection" in w and "may return to it" in w for w in plan["warnings"]
    )


async def test_refresh_collection_flow(
    tmp_path: Path, routes: dict[str, Any], api: respx.MockRouter
) -> None:
    post = api.post(f"/wmi/SMS_Collection('{CID}')/AdminService.RequestRefresh").respond(json={})
    mcp = serve(tmp_path)
    args = {"collection_id": CID, "include_subcollections": True}
    plan = await call(mcp, "refresh_collection", args)
    assert plan["warnings"] and not post.called
    res = await call(
        mcp,
        "refresh_collection",
        {**args, "confirmation_token": plan["confirmation_token"]},
    )
    assert res["applied"] and post.call_count == 1
    assert json.loads(post.calls.last.request.content) == {"includesubcollections": True}
    with pytest.raises(ToolError):  # a token cannot be reused or applied without confirm
        await call(mcp, "refresh_collection", {**args, "confirm": True})
    assert post.call_count == 1


async def test_refresh_refuses_builtin_collection(tmp_path: Path, api: respx.MockRouter) -> None:
    api.get("/wmi/SMS_Collection").respond(
        json={"value": [{**COLLECTION, "CollectionID": "SMS00001", "Name": "All Systems"}]}
    )
    s = make_settings(enable_write=True, audit_log_path=tmp_path / "a.jsonl")
    with pytest.raises(ToolError, match="protected"):
        await call(
            build_server(s, ctx=build_context(s)),
            "refresh_collection",
            {"collection_id": "SMS00001"},
        )


def collection_routes(
    api: respx.MockRouter, *, existing: list[dict[str, Any]] | None = None
) -> None:
    import httpx

    def get(request: Any) -> Any:
        flt = request.url.params.get("$filter", "")
        if "CollectionID eq 'NEW00001'" in flt:
            return httpx.Response(
                200,
                json={"value": [{**COLLECTION, "CollectionID": "NEW00001", "Name": "Test New"}]},
            )
        if "CollectionID eq" in flt:
            return httpx.Response(200, json={"value": [COLLECTION]})
        return httpx.Response(200, json={"value": existing or []})

    api.get("/wmi/SMS_Collection").mock(side_effect=get)


CREATE = {"name": "Test New", "limiting_collection_id": CID, "comment": "pilot"}


async def test_create_collection_flow(tmp_path: Path, api: respx.MockRouter) -> None:
    collection_routes(api)
    post = api.post("/wmi/SMS_Collection").respond(json={"CollectionID": "NEW00001"})
    s = make_settings(
        enable_write=True,
        enable_unverified=True,
        audit_log_path=tmp_path / "a.jsonl",
        allowed_collection_prefixes=["Test"],
    )
    mcp = build_server(s, ctx=build_context(s))
    plan = await call(mcp, "create_collection", CREATE)
    assert plan["targets"][0]["limiting_collection_id"] == CID and not post.called
    res = await call(
        mcp,
        "create_collection",
        {**CREATE, "confirmation_token": plan["confirmation_token"]},
    )
    assert res["applied"] and res["outcome"]["collection_id"] == "NEW00001"
    assert res["resulting_state"]["name"] == "Test New"
    assert json.loads(post.calls.last.request.content) == {
        "Name": "Test New",
        "CollectionType": 2,
        "LimitToCollectionID": CID,
        "RefreshType": 1,
        "Comment": "pilot",
    }


async def test_create_collection_refusals(tmp_path: Path, api: respx.MockRouter) -> None:
    s = make_settings(
        enable_write=True,
        enable_unverified=True,
        audit_log_path=tmp_path / "a.jsonl",
        allowed_collection_prefixes=["Test"],
    )
    mcp = build_server(s, ctx=build_context(s))
    collection_routes(
        api, existing=[{**COLLECTION, "CollectionID": "OLD00001", "Name": "test new"}]
    )
    with pytest.raises(ToolError, match="already exists"):
        await call(mcp, "create_collection", CREATE)
    collection_routes(api)
    with pytest.raises(ToolError, match="outside the configured allow-list"):
        await call(mcp, "create_collection", {**CREATE, "name": "Prod X"})
    with pytest.raises(ToolError, match="may contain letters"):
        await call(mcp, "create_collection", {**CREATE, "name": "x' or 1 eq 1"})
    with pytest.raises(ToolError, match="not a device collection"):
        api.get("/wmi/SMS_Collection").respond(
            json={"value": [{**COLLECTION, "CollectionType": 1}]}
        )
        await call(mcp, "create_collection", CREATE)


async def test_add_by_device_name(
    tmp_path: Path, routes: dict[str, Any], api: respx.MockRouter
) -> None:
    api.get("/wmi/SMS_R_System").respond(json={"value": [DEVICE]})
    mcp = serve(tmp_path)
    args = {"collection_id": CID, "device_names": [DEVICE["Name"]]}
    plan = await call(mcp, "add_collection_members", args)
    assert DEVICE["Name"] in plan["summary"] and not routes["post"].called
    res = await call(
        mcp, "add_collection_members", {**args, "confirmation_token": plan["confirmation_token"]}
    )
    assert res["status"] == "applied" and routes["post"].call_count == 1
