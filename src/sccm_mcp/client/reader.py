"""High-level read operations: OData building, paging/truncation, model mapping.

Everything here is GET-only (it only holds a ``ReadClient``).
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

from pydantic import BaseModel

from sccm_mcp.client import entities as ent
from sccm_mcp.client.odata import (
    AnyOf,
    Clause,
    Contains,
    Entity,
    Eq,
    Gt,
    Lt,
    StartsWith,
    build_params,
    entity_key_path,
    validate_collection_id,
    validate_id,
)
from sccm_mcp.client.read import ReadClient
from sccm_mcp.config import Settings
from sccm_mcp.errors import AdminServiceError, NotFoundError, SccmMcpError, ValidationFailure
from sccm_mcp.models import (
    Administrator,
    AppDeployment,
    AppDeploymentResult,
    Application,
    ApplicationDependencies,
    ApplicationDetail,
    AutoDeploymentRule,
    BaselineAssignment,
    BaselineDetail,
    BaselineState,
    ClientApproval,
    ClientOperation,
    ClientStatus,
    Collection,
    CollectionComparison,
    CollectionDetail,
    CollectionMember,
    CollectionRelation,
    CollectionRule,
    CollectionRules,
    CollectionVariable,
    CollectionVariables,
    ComponentStatus,
    ConfigurationBaseline,
    ConfigurationItem,
    ConsoleUsage,
    ContentDetail,
    ContentOnDistributionPoint,
    ContentStatus,
    Deadline,
    Deadlines,
    DefenderStatus,
    Deployment,
    DeploymentDetail,
    DeploymentResult,
    DeploymentResults,
    DeploymentType,
    Device,
    DeviceBatch,
    DeviceComparison,
    DeviceCompliance,
    DeviceDeployments,
    DeviceHardware,
    DeviceName,
    DeviceProfile,
    DeviceSecurity,
    DeviceService,
    DeviceTimeline,
    DeviceVariables,
    Disk,
    DistributionPoint,
    DistributionPointDetail,
    DuplicateDevice,
    DuplicateDevices,
    EncryptableVolume,
    FleetSummary,
    Folder,
    HardwareModelReport,
    InstalledSoftware,
    InventoryMatch,
    LowDiskDevice,
    MaintenanceTask,
    MaintenanceWindow,
    MaintenanceWindows,
    MissingDevices,
    ModelCount,
    ModelDevice,
    MyPermissions,
    NetworkAdapter,
    NoncompliantDevice,
    NoncompliantRule,
    OsBuildDevice,
    Page,
    PrimaryUser,
    RefreshSchedule,
    RelatedApplication,
    SavedQuery,
    SavedQueryDetail,
    SecurityScope,
    SerialDevice,
    SiteAlert,
    SiteHealth,
    SiteInfo,
    SitePackage,
    SiteSystemStatus,
    SoftwareDifference,
    SoftwareHit,
    SoftwareUpdate,
    SoftwareUpdateDetail,
    SoftwareVersionReport,
    StaleDevice,
    TaskSequence,
    TimelineEvent,
    UpdateCompliance,
    UpdateDeployment,
    UpdateGroup,
    UpdateGroupDeployment,
    UpdateGroupDetail,
    UpdateStatus,
    UpdateSyncStatus,
    User,
    UserDeployments,
    UserDetail,
    UserDevice,
    VersionCount,
)

M = TypeVar("M", bound=BaseModel)


class Reader:
    def __init__(self, client: ReadClient, settings: Settings) -> None:
        self._c = client
        self._s = settings

    # --- generic query ---
    async def _query(
        self,
        entity: Entity,
        model: type[M],
        *,
        where: list[Clause] | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[M]:
        limit = limit or self._s.default_page_size
        limit = min(limit, self._s.max_page_size)
        # Ask for one extra row to detect truncation without a $count call.
        params = build_params(
            entity,
            select=sorted(entity.fields),
            where=where,
            top=limit + 1,
            skip=offset,
            max_top=self._s.max_page_size + 1,
        )
        data = await self._c.get(entity.path, params)
        rows = _rows(data)
        has_more = len(rows) > limit or "@odata.nextLink" in data
        rows = rows[:limit]
        items = [model.model_validate(r) for r in rows]
        return Page[M](
            items=items,
            count=len(items),
            offset=offset,
            truncated=has_more,
            next_offset=offset + len(items) if has_more else None,
            notice=(
                f"Results truncated at {limit}; call again with offset={offset + len(items)}."
                if has_more
                else None
            ),
        )

    async def _one(self, entity: Entity, model: type[M], key: int) -> M:
        data = await self._c.get(
            entity_key_path(entity, key), build_params(entity, select=sorted(entity.fields))
        )
        if not isinstance(data, dict) or not data or ("value" in data and not data["value"]):
            raise NotFoundError(f"No {entity.path.split('/')[-1]} with ID {key}.")
        if "value" in data:
            data = data["value"][0]
        return model.model_validate(data)

    async def _scan(
        self,
        entity: Entity,
        select: list[str],
        *,
        where: list[Clause] | None = None,
        cap: int = 5000,
    ) -> tuple[list[dict[str, Any]], bool]:
        """All matching rows up to ``cap`` (pages of 1000) and whether more exist."""
        rows: list[dict[str, Any]] = []
        while len(rows) <= cap:
            top = min(1000, cap + 1 - len(rows))
            data = await self._c.get(
                entity.path,
                build_params(
                    entity, select=select, where=where, top=top, skip=len(rows), max_top=1000
                ),
            )
            got = _rows(data)
            rows += got
            if len(got) < top and "@odata.nextLink" not in data:
                break
            if not got:
                break
        return rows[:cap], len(rows) > cap

    # --- verified-route reads ---
    async def get_site_info(self) -> SiteInfo:
        data = await self._c.get(
            ent.SITE.path, build_params(ent.SITE, select=sorted(ent.SITE.fields), top=1)
        )
        rows = _rows(data)
        if not rows:
            raise NotFoundError("The site did not return SMS_Site information.")
        return SiteInfo.model_validate(rows[0])

    async def get_device(
        self, *, resource_id: int | None = None, name: str | None = None
    ) -> Device:
        if (resource_id is None) == (name is None):
            raise ValidationFailure("Provide exactly one of resource_id or name.")
        if resource_id is not None:
            return await self._one(ent.DEVICE, Device, validate_id(resource_id))
        assert name is not None  # noqa: S101 - narrowed above
        page = await self._query(ent.DEVICE, Device, where=[Eq("Name", name)], limit=2)
        if not page.items:
            raise NotFoundError(f"No device named {name!r}.")
        if len(page.items) > 1:
            raise ValidationFailure(f"Device name {name!r} is ambiguous; use resource_id.")
        return page.items[0]

    async def search_devices(
        self,
        name: str,
        *,
        match: str = "startswith",
        client_only: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[Device]:
        where: list[Clause] = [
            StartsWith("Name", name) if match == "startswith" else Contains("Name", name)
        ]
        if match not in {"startswith", "contains"}:
            raise ValidationFailure("match must be 'startswith' or 'contains'.")
        if client_only:
            where.append(Eq("Client", 1))
        return await self._query(ent.DEVICE, Device, where=where, limit=limit, offset=offset)

    async def get_device_collections(self, resource_id: int) -> list[Collection]:
        """Documented call: Device(<id>)/ResourceCollectionMembership?$expand=Collection&$select=Collection."""
        path = f"{entity_key_path(ent.V1_DEVICE, validate_id(resource_id))}/ResourceCollectionMembership"
        data = await self._c.get(
            path, build_params(ent.V1_DEVICE, select=["Collection"], expand=["Collection"])
        )
        out: list[Collection] = []
        for row in _rows(data):
            c = row.get("Collection", row) if isinstance(row, dict) else {}
            if isinstance(c, dict) and "SiteID" in c:
                # Verified live: in the v1.0 entity the ConfigMgr collection ID (e.g. "XYZ00014")
                # is `SiteID`; `CollectionID` is an internal integer.
                out.append(
                    Collection.model_validate(
                        {
                            "CollectionID": c["SiteID"],
                            "Name": c.get("CollectionName"),
                            "Comment": c.get("CollectionComment"),
                            "CollectionType": c.get("CollectionType"),
                            "LimitToCollectionID": c.get("LimitToCollectionID"),
                        }
                    )
                )
        return out[: self._s.max_page_size]

    async def list_collections(
        self,
        *,
        name_prefix: str | None = None,
        collection_type: int | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[Collection]:
        where: list[Clause] = []
        if name_prefix:
            where.append(StartsWith("Name", name_prefix))
        if collection_type is not None:
            if collection_type not in (1, 2):
                raise ValidationFailure("collection_type must be 1 (user) or 2 (device).")
            where.append(Eq("CollectionType", collection_type))
        return await self._query(
            ent.COLLECTION, Collection, where=where, limit=limit, offset=offset
        )

    async def get_collection_detail(self, collection_id: str) -> CollectionDetail:
        where: list[Clause] = [Eq("CollectionID", validate_collection_id(collection_id))]
        page = await self._query(ent.COLLECTION_DETAIL, CollectionDetail, where=where, limit=1)
        if not page.items:
            raise NotFoundError(f"No collection {collection_id}.")
        detail = page.items[0]
        if detail.refresh_type in (2, 6):
            # RefreshSchedule is a lazy property: only the key URL form returns it.
            cid = validate_collection_id(collection_id)
            rows = _rows(await self._c.get(f"wmi/SMS_Collection('{cid}')", {}))
            tokens = (rows[0].get("RefreshSchedule") if rows else None) or []
            detail.refresh_schedule = [RefreshSchedule.model_validate(t) for t in tokens]
        return detail

    async def list_unapproved_or_blocked_devices(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[ClientApproval]:
        where: list[Clause] = [AnyOf((Eq("IsApproved", 0), Eq("IsBlocked", True)))]
        return await self._query(
            ent.COMBINED_DEVICE, ClientApproval, where=where, limit=limit, offset=offset
        )

    async def get_user(
        self, *, resource_id: int | None = None, name: str | None = None
    ) -> UserDetail:
        if (resource_id is None) == (name is None):
            raise ValidationFailure("Provide exactly one of resource_id or name.")
        if resource_id is not None:
            clause = Eq("ResourceId", validate_id(resource_id))
        else:
            assert name is not None  # noqa: S101 - narrowed above
            clause = Eq("UniqueUserName" if "\\" in name else "UserName", name)
        page = await self._query(ent.USER_DETAIL, UserDetail, where=[clause], limit=2)
        if not page.items:
            raise NotFoundError(f"No user {name or resource_id!r}.")
        if len(page.items) > 1:
            raise ValidationFailure(f"User name {name!r} is ambiguous; use DOMAIN\\user.")
        return page.items[0]

    async def _user_collection_ids(self, resource_id: int) -> tuple[list[str], bool]:
        await self.get_user(resource_id=resource_id)  # a device ID is not a user
        rows, cut = await self._scan(
            ent.COLLECTION_MEMBER,
            ["CollectionID"],
            where=[Eq("ResourceID", resource_id)],
        )
        return sorted({r["CollectionID"] for r in rows if r.get("CollectionID")}), cut

    async def get_user_collections(self, resource_id: int) -> list[Collection]:
        ids, _cut = await self._user_collection_ids(resource_id)  # 5000 is far above real use
        out: list[Collection] = []
        for start in range(0, len(ids), 40):  # keeps the $filter URL short
            rows, _cut = await self._scan(
                ent.COLLECTION,
                sorted(ent.COLLECTION.fields),
                where=[AnyOf(tuple(Eq("CollectionID", i) for i in ids[start : start + 40]))],
                cap=40,
            )
            out += [Collection.model_validate(r) for r in rows]
        return out

    async def get_user_deployments(self, resource_id: int) -> UserDeployments:
        ids, cut = await self._user_collection_ids(resource_id)
        deployments, truncated = await self._deployments_for(ids)
        truncated |= cut
        return UserDeployments(
            resource_id=resource_id,
            collections_checked=len(ids),
            deployments=deployments,
            truncated=truncated,
            notice="The list is partial." if truncated else None,
        )

    # --- UNVERIFIED reads (gated by SCCM_MCP_ENABLE_UNVERIFIED) ---
    async def get_collection_members(
        self, collection_id: str, *, limit: int | None = None, offset: int = 0
    ) -> Page[CollectionMember]:
        where: list[Clause] = [Eq("CollectionID", validate_collection_id(collection_id))]
        return await self._query(
            ent.COLLECTION_MEMBER, CollectionMember, where=where, limit=limit, offset=offset
        )

    async def get_client_status(self, resource_id: int) -> ClientStatus:
        rid = validate_id(resource_id)
        page = await self._query(
            ent.CLIENT_SUMMARY, ClientStatus, where=[Eq("ResourceID", rid)], limit=1
        )
        if not page.items:
            raise NotFoundError(f"No client health data for device {rid}.")
        status = page.items[0]
        with contextlib.suppress(AdminServiceError):  # version is a nice-to-have
            status.client_version = (await self.get_device(resource_id=rid)).client_version
        with contextlib.suppress(AdminServiceError):  # so are the boundary groups
            rows, _ = await self._scan(
                ent.DEVICE_ACTIVITY, ["BoundaryGroups"], where=[Eq("ResourceID", rid)], cap=1
            )
            status.boundary_groups = (rows[0].get("BoundaryGroups") or None) if rows else None
        return status

    async def list_applications(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[Application]:
        where: list[Clause] = (
            [Contains("LocalizedDisplayName", name_contains)] if name_contains else []
        )
        return await self._query(
            ent.APPLICATION, Application, where=where, limit=limit, offset=offset
        )

    async def get_application(self, ci_id: int) -> ApplicationDetail:
        page = await self._query(
            ent.APPLICATION_DETAIL,
            ApplicationDetail,
            where=[Eq("CI_ID", validate_id(ci_id))],
            limit=1,
        )
        if not page.items:
            raise NotFoundError(f"No application {ci_id}.")
        return page.items[0]

    async def list_superseded_applications(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[Application]:
        return await self._query(
            ent.APPLICATION,
            Application,
            where=[Eq("IsSuperseded", True)],
            limit=limit,
            offset=offset,
        )

    async def get_baseline(self, ci_id: int) -> BaselineDetail:
        page = await self._query(
            ent.BASELINE_DETAIL, BaselineDetail, where=[Eq("CI_ID", validate_id(ci_id))], limit=1
        )
        if not page.items:
            raise NotFoundError(f"No configuration baseline {ci_id}.")
        return page.items[0]

    async def find_devices_by_os_build(
        self, build: str, *, limit: int | None = None, offset: int = 0
    ) -> Page[OsBuildDevice]:
        # Four parts is a whole build; with three, the dot keeps 2610 from matching 26100.
        clause: Clause = (
            Eq("DeviceOSBuild", build)
            if build.count(".") == 3
            else StartsWith("DeviceOSBuild", build + ".")
        )
        return await self._query(
            ent.OS_BUILD_DEVICE, OsBuildDevice, where=[clause], limit=limit, offset=offset
        )

    async def get_site_maintenance_tasks(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[MaintenanceTask]:
        return await self._query(ent.MAINTENANCE_TASK, MaintenanceTask, limit=limit, offset=offset)

    async def list_content_status(
        self,
        *,
        name_contains: str | None = None,
        failed_only: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[ContentStatus]:
        where: list[Clause] = []
        if name_contains:
            where.append(Contains("SoftwareName", name_contains))
        if failed_only:
            where.append(Gt("NumberErrors", 0))
        return await self._query(
            ent.CONTENT, ContentStatus, where=where, limit=limit, offset=offset
        )

    async def get_content_status(self, package_id: str) -> ContentDetail:
        key: list[Clause] = [Eq("PackageID", package_id)]
        page = await self._query(ent.CONTENT, ContentStatus, where=key, limit=1)
        if not page.items:
            raise NotFoundError(f"No content with package ID {package_id}.")
        points = await self._query(ent.CONTENT_DP, ContentOnDistributionPoint, where=key, limit=200)
        for point in points.items:
            # NAL path: ["Display=\\server\"]MSWNET:[...]\\server\
            match = re.search(r'\\\\([^\\"\]]+)', point.server or "")
            point.server = match.group(1) if match else point.server
        return ContentDetail(content=page.items[0], distribution_points=points.items)

    async def get_device_compliance(self, resource_id: int) -> DeviceCompliance:
        states = await self._query(
            ent.COMPLIANCE_STATE,
            BaselineState,
            where=[Eq("ResourceID", validate_id(resource_id))],
            limit=200,
        )
        if states.items:
            # BaselineID contains "/", which filters reject, so names are matched here.
            rows, _ = await self._scan(ent.BASELINE_NAME, ["CI_UniqueID", "LocalizedDisplayName"])
            names = {r.get("CI_UniqueID"): r.get("LocalizedDisplayName") for r in rows}
            for state in states.items:
                state.baseline_name = names.get(state.baseline_unique_id)
        return DeviceCompliance(resource_id=resource_id, baselines=states.items)

    async def list_noncompliant_baseline_devices(
        self, ci_id: int, *, limit: int | None = None, offset: int = 0
    ) -> Page[NoncompliantRule]:
        return await self._query(
            ent.BASELINE_NONCOMPLIANT,
            NoncompliantRule,
            where=[Eq("BL_ID", validate_id(ci_id))],
            limit=limit,
            offset=offset,
        )

    async def list_configuration_items(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[ConfigurationItem]:
        # Types 3 to 5; the same class also holds updates, baselines and platforms.
        where: list[Clause] = [Gt("CIType_ID", 2), Lt("CIType_ID", 6)]
        if name_contains:
            where.append(Contains("LocalizedDisplayName", name_contains))
        return await self._query(
            ent.CONFIGURATION_ITEM, ConfigurationItem, where=where, limit=limit, offset=offset
        )

    async def list_queries(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[SavedQuery]:
        where: list[Clause] = [Contains("Name", name_contains)] if name_contains else []
        return await self._query(ent.QUERY, SavedQuery, where=where, limit=limit, offset=offset)

    async def get_query(self, query_id: str) -> SavedQueryDetail:
        page = await self._query(
            ent.QUERY_DETAIL, SavedQueryDetail, where=[Eq("QueryID", query_id)], limit=1
        )
        if not page.items:
            raise NotFoundError(f"No query {query_id}.")
        return page.items[0]

    async def _related(self, relation: int, column: str, ids: list[int]) -> list[tuple[int, int]]:
        """(FromCIID, ToCIID) of one relation type where ``column`` is any of ``ids``."""
        pairs: list[tuple[int, int]] = []
        for start in range(0, len(ids), 50):
            rows, _ = await self._scan(
                ent.CI_RELATION,
                ["FromCIID", "ToCIID"],
                where=[
                    Eq("RelationType", relation),
                    AnyOf(tuple(Eq(column, i) for i in ids[start : start + 50])),
                ],
            )
            pairs += [(r["FromCIID"], r["ToCIID"]) for r in rows]
        return pairs

    async def _current(self, entity: Entity, model: type[M], ids: set[int]) -> list[M]:
        """Rows of ``entity`` for these CI_IDs; IDs of old revisions are not found."""
        wanted = sorted(ids)
        found: list[M] = []
        for start in range(0, len(wanted), 50):
            where: list[Clause] = [AnyOf(tuple(Eq("CI_ID", i) for i in wanted[start : start + 50]))]
            found += (await self._query(entity, model, where=where, limit=50)).items
        return found

    # SMS_CIRelation type codes are not documented; they were matched against the
    # application and deployment type flags of a live site: 9 app to deployment type,
    # 10 deployment type depends on deployment type, 15 app supersedes app.
    async def list_deployment_types(self, ci_id: int) -> list[DeploymentType]:
        await self.get_application(ci_id)
        ids = {to for _, to in await self._related(9, "FromCIID", [ci_id])}
        found = await self._current(ent.DEPLOYMENT_TYPE, DeploymentType, ids)
        return sorted(found, key=lambda d: d.priority or 0)

    async def get_application_dependencies(self, ci_id: int) -> ApplicationDependencies:
        # Each query takes a second or two on a live site, so independent ones run together.
        _, types, replaced, replacing = await asyncio.gather(
            self.get_application(ci_id),
            self._related(9, "FromCIID", [ci_id]),
            self._related(15, "FromCIID", [ci_id]),
            self._related(15, "ToCIID", [ci_id]),
        )
        own = [to for _, to in types]

        async def apps(ids: set[int]) -> list[RelatedApplication]:
            return await self._current(ent.APPLICATION, RelatedApplication, ids - {ci_id})

        async def owners(dt_ids: set[int]) -> list[RelatedApplication]:
            pairs = await self._related(9, "ToCIID", sorted(dt_ids))
            return await apps({app for app, _ in pairs})

        needs, needed = await asyncio.gather(
            self._related(10, "FromCIID", own), self._related(10, "ToCIID", own)
        )
        depends_on, required_by, supersedes, superseded_by = await asyncio.gather(
            owners({to for _, to in needs}),
            owners({frm for frm, _ in needed}),
            apps({to for _, to in replaced}),
            apps({frm for frm, _ in replacing}),
        )
        return ApplicationDependencies(
            ci_id=ci_id,
            depends_on=depends_on,
            required_by=required_by,
            supersedes=supersedes,
            superseded_by=superseded_by,
        )

    async def get_collection_variables(self, collection_id: str) -> CollectionVariables:
        cid = validate_collection_id(collection_id)
        await self.get_collection(cid)
        try:  # variables are a lazy property, returned only by the key URL form
            rows = _rows(await self._c.get(f"wmi/SMS_CollectionSettings('{cid}')", {}))
        except NotFoundError:  # a collection without any settings has no object
            rows = []
        raw = (rows[0].get("CollectionVariables") or []) if rows else []
        return CollectionVariables(
            collection_id=cid,
            variables=[CollectionVariable.model_validate(v) for v in raw],
        )

    async def get_update_group(
        self,
        *,
        group_id: int | None = None,
        deployment_id: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> UpdateGroupDetail:
        if (group_id is None) == (deployment_id is None):
            raise ValidationFailure("Provide exactly one of group_id or deployment_id.")
        if deployment_id is not None:
            did = deployment_id.strip()
            if not _GUID.fullmatch(did):
                raise ValidationFailure(
                    "deployment_id must look like {XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}."
                )
            did = "{" + did.strip("{}") + "}"
            rows, _ = await self._scan(
                ent.UPDATE_GROUP_ASSIGNMENT,
                ["AssignedUpdateGroup"],
                where=[Eq("AssignmentUniqueID", did)],
                cap=1,
            )
            if not rows:
                raise NotFoundError(f"{did} is not a deployment of a software update group.")
            group_id = rows[0]["AssignedUpdateGroup"]
        gid = validate_id(group_id or 0)
        # Relation type 1 is group to update; it matched AssignedCIs on a live site.
        (deployed, cut), named, related = await asyncio.gather(
            self._scan(
                ent.UPDATE_GROUP_ASSIGNMENT,
                sorted(ent.UPDATE_GROUP_ASSIGNMENT.fields),
                where=[Eq("AssignedUpdateGroup", gid)],
            ),
            self._current(ent.UPDATE_GROUP, UpdateGroup, {gid}),
            self._related(1, "FromCIID", [gid]),
        )
        ids = sorted({to for _, to in related})
        if not ids and not named:
            raise NotFoundError(f"No software update group {gid}.")
        size = min(limit or 25, 50)
        found = await self._current(
            ent.SOFTWARE_UPDATE, SoftwareUpdate, set(ids[offset : offset + size])
        )
        more = offset + size < len(ids)
        return UpdateGroupDetail(
            group_id=gid,
            name=named[0].name if named else None,
            deployments=[UpdateGroupDeployment.model_validate(d) for d in deployed],
            updates=Page(
                items=found,
                count=len(found),
                offset=offset,
                truncated=more,
                next_offset=offset + size if more else None,
                notice=f"The group has {len(ids)} updates."
                + (" Only the first 5000 deployments are listed." if cut else ""),
            ),
        )

    async def get_distribution_point(self, server_name: str) -> DistributionPointDetail:
        page = await self._query(
            ent.SITE_SYSTEM_ROLE,
            DistributionPointDetail,
            where=[Eq("RoleName", "SMS Distribution Point"), Eq("ServerName", server_name)],
            limit=1,
        )
        if not page.items:
            raise NotFoundError(f"No distribution point {server_name}.")
        point = page.items[0]
        rows, cut = await self._scan(
            ent.DP_CONTENT,
            ["PackageID", "ServerNALPath"],
            where=[Contains("ServerNALPath", point.server or server_name)],
            cap=20000,
        )
        mark = f"display=\\\\{(point.server or server_name).lower()}\\"
        point.content_items = len(
            {r.get("PackageID") for r in rows if mark in str(r.get("ServerNALPath")).lower()}
        )
        if cut:
            point.notice = "Only the first 20000 content rows were counted."
        return point

    async def get_package(self, package_id: str) -> SitePackage:
        where: list[Clause] = [Eq("PackageID", validate_collection_id(package_id))]
        page = await self._query(ent.PACKAGE, SitePackage, where=where, limit=1)
        if not page.items:
            raise NotFoundError(f"No package {package_id}.")
        return page.items[0]

    async def get_task_sequence(self, package_id: str) -> TaskSequence:
        where: list[Clause] = [Eq("PackageID", validate_collection_id(package_id))]
        page = await self._query(ent.TASK_SEQUENCE, TaskSequence, where=where, limit=1)
        if not page.items:
            raise NotFoundError(f"No task sequence {package_id}.")
        return page.items[0]

    async def _lazy(self, path: str, prop: str) -> list[dict[str, Any]]:
        """A lazy array property; an object with no settings does not exist."""
        try:
            rows = _rows(await self._c.get(path, {}))
        except NotFoundError:
            return []
        return (rows[0].get(prop) or []) if rows else []

    async def _windows(self, cid: str) -> list[MaintenanceWindow]:
        raw = await self._lazy(f"wmi/SMS_CollectionSettings('{cid}')", "ServiceWindows")
        return [MaintenanceWindow.model_validate(w | {"collection_id": cid}) for w in raw]

    async def get_maintenance_windows(self, collection_id: str) -> MaintenanceWindows:
        cid = validate_collection_id(collection_id)
        await self.get_collection(cid)
        return MaintenanceWindows(windows=await self._windows(cid))

    async def get_device_maintenance_windows(self, resource_id: int) -> MaintenanceWindows:
        rid = validate_id(resource_id)
        await self.get_device(resource_id=rid)
        # Most collections have no settings object; ask only those that do.
        (settings, _), collections = await asyncio.gather(
            self._scan(ent.COLLECTION_SETTINGS, ["CollectionID"]),
            self.get_device_collections(rid),
        )
        have = {s["CollectionID"] for s in settings}
        gate = asyncio.Semaphore(8)

        async def one(cid: str) -> list[MaintenanceWindow]:
            async with gate:
                return await self._windows(validate_collection_id(cid))

        found = await asyncio.gather(
            *(one(c.collection_id) for c in collections if c.collection_id in have)
        )
        return MaintenanceWindows(windows=[w for group in found for w in group])

    async def get_device_variables(self, resource_id: int) -> DeviceVariables:
        rid = validate_id(resource_id)
        await self.get_device(resource_id=rid)
        raw = await self._lazy(f"wmi/SMS_MachineSettings({rid})", "MachineVariables")
        return DeviceVariables(
            resource_id=rid, variables=[CollectionVariable.model_validate(v) for v in raw]
        )

    async def get_device_services(
        self,
        resource_id: int,
        *,
        name_contains: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[DeviceService]:
        # Always filtered by device: the unfiltered inventory table times out.
        where: list[Clause] = [Eq("ResourceID", validate_id(resource_id))]
        if name_contains:
            where.append(Contains("DisplayName", name_contains))
        return await self._query(
            ent.SERVICE, DeviceService, where=where, limit=limit, offset=offset
        )

    async def get_device_profiles(
        self, resource_id: int, *, limit: int | None = None, offset: int = 0
    ) -> Page[DeviceProfile]:
        return await self._query(
            ent.USER_PROFILE,
            DeviceProfile,
            where=[Eq("ResourceID", validate_id(resource_id))],
            limit=limit,
            offset=offset,
        )

    async def get_device_defender(self, resource_id: int) -> DefenderStatus:
        page = await self._query(
            ent.DEFENDER,
            DefenderStatus,
            where=[Eq("ResourceID", validate_id(resource_id))],
            limit=1,
        )
        if not page.items:
            raise NotFoundError(f"No Defender status for device {resource_id}.")
        return page.items[0]

    async def get_device_bitlocker(self, resource_id: int) -> list[EncryptableVolume]:
        page = await self._query(
            ent.BITLOCKER,
            EncryptableVolume,
            where=[Eq("ResourceID", validate_id(resource_id))],
            limit=50,
        )
        return page.items

    async def get_user_devices(self, user: str) -> list[UserDevice]:
        rows, cut = await self._scan(
            ent.COMBINED_DEVICE,
            ["ResourceID", "Name", "PrimaryUser"],
            where=[Contains("PrimaryUser", user)],
        )
        if cut:
            raise ValidationFailure("Too many devices match; give the full DOMAIN\\user.")
        wanted = user.lower()

        def is_user(entry: str) -> bool:
            entry = entry.strip().lower()
            return entry == wanted or ("\\" not in wanted and entry.split("\\")[-1] == wanted)

        # PrimaryUser is a comma-separated list, and "contoso\\al" is inside "contoso\\alex".
        return [
            UserDevice.model_validate(r)
            for r in rows
            if any(is_user(e) for e in str(r.get("PrimaryUser")).split(","))
        ]

    async def list_deployments(
        self, *, collection_id: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[Deployment]:
        where: list[Clause] = (
            [Eq("CollectionID", validate_collection_id(collection_id))] if collection_id else []
        )
        return await self._query(
            ent.DEPLOYMENT, Deployment, where=where, limit=limit, offset=offset
        )

    async def get_deployment(self, deployment_id: str) -> DeploymentDetail:
        did = deployment_id.strip()
        if _GUID.fullmatch(did):
            did = "{" + did.strip("{}") + "}"
        page = await self._query(
            ent.DEPLOYMENT_DETAIL, DeploymentDetail, where=[Eq("DeploymentID", did)], limit=1
        )
        if not page.items:
            raise NotFoundError(f"No deployment {did}.")
        return page.items[0]

    async def get_software_update(
        self, *, update_id: int | None = None, article_id: str | None = None
    ) -> list[SoftwareUpdateDetail]:
        if (update_id is None) == (article_id is None):
            raise ValidationFailure("Provide exactly one of update_id or article_id.")
        clause = (
            Eq("CI_ID", validate_id(update_id))
            if update_id is not None
            else Eq("ArticleID", (article_id or "").upper().removeprefix("KB"))
        )
        page = await self._query(
            ent.SOFTWARE_UPDATE_DETAIL, SoftwareUpdateDetail, where=[clause], limit=50
        )
        if not page.items:
            raise NotFoundError(f"No software update {update_id or article_id}.")
        return page.items

    async def list_noncompliant_devices(
        self, update_id: int, *, limit: int | None = None, offset: int = 0
    ) -> Page[NoncompliantDevice]:
        # Always filtered by CI_ID: the unfiltered table times the site out.
        page = await self._query(
            ent.UPDATE_COMPLIANCE,
            NoncompliantDevice,
            where=[Eq("CI_ID", validate_id(update_id)), Eq("Status", 2)],
            limit=limit,
            offset=offset,
        )
        names = await self._device_names([d.device_id for d in page.items if d.device_id])
        for d in page.items:
            d.device_name = names.get(d.device_id or 0)
        return page

    async def get_deployment_results(
        self,
        deployment_id: str,
        *,
        status_code: int | None = None,
        resource_id: int | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> DeploymentResults:
        """Per-device results of an application or software update deployment."""
        did = deployment_id.strip()
        if not _GUID.fullmatch(did):
            raise ValidationFailure(
                "deployment_id must look like {XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}."
            )
        did = "{" + did.strip("{}") + "}"
        found = await self._query(
            ent.DEPLOYMENT, Deployment, where=[Eq("DeploymentID", did)], limit=1
        )
        if not found.items:
            raise NotFoundError(f"No deployment {did}.")
        dep = found.items[0]
        kind = _DEPLOYMENT_KINDS.get(dep.feature_type or -1)
        if kind is None or dep.assignment_id is None:
            raise ValidationFailure(
                f"Per-device results are supported for applications and software updates only "
                f"(this deployment has FeatureType {dep.feature_type})."
            )
        where: list[Clause] = [Eq("AssignmentID", dep.assignment_id)]
        if status_code is not None:
            where.append(Eq("StatusType", status_code))
        if resource_id is not None:
            column = "MachineID" if kind == "application" else "ResourceID"
            where.append(Eq(column, validate_id(resource_id)))
        if kind == "application":
            results: Any = await self._query(
                ent.DEPLOYMENT_APP_RESULT,
                AppDeploymentResult,
                where=where,
                limit=limit,
                offset=offset,
            )
        else:
            results = await self._query(
                ent.DEPLOYMENT_UPDATE_RESULT,
                DeploymentResult,
                where=where,
                limit=limit,
                offset=offset,
            )
        return DeploymentResults(deployment=dep, kind=kind, results=results)

    async def get_device_update_compliance(
        self, resource_id: int, *, status: str = "required", limit: int | None = None
    ) -> UpdateCompliance:
        """Update status of one device: counts over all rows plus the rows of one status."""
        rid = validate_id(resource_id)
        if status != "all" and status not in _UPDATE_CODES:
            raise ValidationFailure(f"status must be one of: all, {', '.join(_UPDATE_CODES)}.")
        limit = min(limit or self._s.default_page_size, self._s.max_page_size)
        cap = _UPDATE_READ_CAP
        data = await self._c.get(
            ent.UPDATE_COMPLIANCE.path,
            build_params(
                ent.UPDATE_COMPLIANCE,
                select=sorted(ent.UPDATE_COMPLIANCE.fields),
                where=[Eq("MachineID", rid)],
                top=cap + 1,
                max_top=cap + 1,
            ),
        )
        rows = _rows(data)
        cut = len(rows) > cap
        items = [UpdateStatus.model_validate(r) for r in rows[:cap]]
        names = {v: k for k, v in _UPDATE_CODES.items()}
        counts: dict[str, int] = {}
        for i in items:
            label = names.get(i.status_code if i.status_code is not None else -1, "other")
            counts[label] = counts.get(label, 0) + 1
        shown = [i for i in items if status == "all" or i.status_code == _UPDATE_CODES[status]]
        trimmed = len(shown) > limit
        notice = None
        if cut:
            notice = f"Only the first {cap} update rows were read; counts are partial."
        elif trimmed:
            notice = f"Showing {limit} of {len(shown)} updates; raise limit to see more."
        return UpdateCompliance(
            resource_id=rid,
            counts=counts,
            compliant=counts.get("required", 0) == 0 and bool(items),
            items=shown[:limit],
            truncated=cut or trimmed,
            notice=notice,
        )

    async def list_task_sequences(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[TaskSequence]:
        where: list[Clause] = [Contains("Name", name_contains)] if name_contains else []
        return await self._query(
            ent.TASK_SEQUENCE, TaskSequence, where=where, limit=limit, offset=offset
        )

    async def list_configuration_baselines(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[ConfigurationBaseline]:
        where: list[Clause] = (
            [Contains("LocalizedDisplayName", name_contains)] if name_contains else []
        )
        return await self._query(
            ent.BASELINE, ConfigurationBaseline, where=where, limit=limit, offset=offset
        )

    async def list_baseline_assignments(
        self, *, collection_id: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[BaselineAssignment]:
        where: list[Clause] = (
            [Eq("TargetCollectionID", validate_collection_id(collection_id))]
            if collection_id
            else []
        )
        return await self._query(
            ent.BASELINE_ASSIGNMENT, BaselineAssignment, where=where, limit=limit, offset=offset
        )

    async def list_stale_devices(
        self,
        *,
        days: int = 30,
        no_client: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[StaleDevice]:
        """Clients not seen for ``days`` days, or (no_client) devices without a client."""
        if not 1 <= days <= 3650:
            raise ValidationFailure("days must be between 1 and 3650.")
        where: list[Clause] = (
            [Eq("IsClient", False)]
            if no_client
            else [
                Eq("IsClient", True),
                Lt("LastActiveTime", datetime.now(UTC) - timedelta(days=days)),
            ]
        )
        return await self._query(
            ent.DEVICE_ACTIVITY, StaleDevice, where=where, limit=limit, offset=offset
        )

    async def list_software_updates(
        self,
        *,
        name_contains: str | None = None,
        article_id: str | None = None,
        missing_only: bool = True,
        include_superseded: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[SoftwareUpdate]:
        """Updates (not expired; superseded ones only on request); by default only those missing somewhere."""
        where: list[Clause] = [Eq("IsExpired", False)]
        if not include_superseded:
            where.append(Eq("IsSuperseded", False))
        if missing_only:
            where.append(Gt("NumMissing", 0))
        if name_contains:
            where.append(Contains("LocalizedDisplayName", name_contains))
        if article_id:
            if not re.fullmatch(r"\d{1,10}", article_id):
                raise ValidationFailure("article_id must be digits only, e.g. 5031539.")
            where.append(Eq("ArticleID", article_id))
        return await self._query(
            ent.SOFTWARE_UPDATE, SoftwareUpdate, where=where, limit=limit, offset=offset
        )

    async def list_update_groups(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[UpdateGroup]:
        where: list[Clause] = (
            [Contains("LocalizedDisplayName", name_contains)] if name_contains else []
        )
        return await self._query(
            ent.UPDATE_GROUP, UpdateGroup, where=where, limit=limit, offset=offset
        )

    async def list_distribution_points(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[DistributionPoint]:
        return await self._query(
            ent.SITE_SYSTEM_ROLE,
            DistributionPoint,
            where=[Eq("RoleName", "SMS Distribution Point")],
            limit=limit,
            offset=offset,
        )

    async def list_packages(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[SitePackage]:
        where: list[Clause] = [Contains("Name", name_contains)] if name_contains else []
        return await self._query(ent.PACKAGE, SitePackage, where=where, limit=limit, offset=offset)

    async def list_site_systems(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[SiteSystemStatus]:
        page = await self._query(
            ent.SITE_SYSTEM_STATUS, SiteSystemStatus, limit=limit, offset=offset
        )
        for item in page.items:
            m = re.search(r"Display=\\\\([^\\\"]+)", item.site_system or "")
            item.server = m.group(1) if m else None
        return page

    async def list_component_status(
        self,
        *,
        problems_only: bool = True,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[ComponentStatus]:
        # One row per component and tally interval exists; keep a single interval.
        where: list[Clause] = [Eq("TallyInterval", _SINCE_MIDNIGHT)]
        if problems_only:
            where.append(AnyOf((Gt("Errors", 0), Gt("Warnings", 0))))
        return await self._query(
            ent.COMPONENT_STATUS, ComponentStatus, where=where, limit=limit, offset=offset
        )

    async def get_update_sync_status(self) -> list[UpdateSyncStatus]:
        page = await self._query(ent.SUP_SYNC, UpdateSyncStatus, limit=10)
        return page.items

    async def list_administrators(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[Administrator]:
        where: list[Clause] = [Contains("LogonName", name_contains)] if name_contains else []
        return await self._query(ent.ADMIN, Administrator, where=where, limit=limit, offset=offset)

    async def get_my_permissions(self, logon_name: str | None = None) -> MyPermissions:
        """Roles, security scopes and collections of an administrative user (default: this account)."""
        name = logon_name or _logon_name(self._s.username)
        if not name:
            raise ValidationFailure(
                "This site uses the ambient Kerberos ticket, so the account name is unknown; "
                "pass logon_name as DOMAIN\\user."
            )
        page = await self._query(ent.ADMIN, Administrator, where=[Eq("LogonName", name)], limit=1)
        if not page.items:
            return MyPermissions(
                logon_name=name,
                found=False,
                notice=(
                    "No administrative user with this name is visible. Either the name is wrong "
                    "or the account lacks the Read right on Administrative Users (ConfigMgr then "
                    "answers with no rows instead of an error), in which case objects outside "
                    "your scope are hidden the same way: empty lists elsewhere may not be empty."
                ),
            )
        admin = page.items[0]
        out = MyPermissions(logon_name=name, found=True, administrator=admin)
        for attr, prop in (
            ("roles", "RoleNames"),
            ("security_scopes", "CategoryNames"),
            ("collections", "CollectionNames"),
        ):
            with contextlib.suppress(AdminServiceError):
                data = await self._c.get(f"wmi/SMS_Admin({admin.admin_id})/{prop}", {})
                vals = data.get("value") if isinstance(data, dict) else None
                if isinstance(vals, list):
                    setattr(out, attr, [str(v) for v in vals])
        if out.roles is None:
            out.notice = "Roles, scopes and collections could not be read (lazy properties)."
        return out

    async def list_users(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[User]:
        where: list[Clause] = [Contains("Name", name_contains)] if name_contains else []
        return await self._query(ent.USER, User, where=where, limit=limit, offset=offset)

    async def list_auto_deployment_rules(
        self, *, name_contains: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[AutoDeploymentRule]:
        where: list[Clause] = [Contains("Name", name_contains)] if name_contains else []
        return await self._query(
            ent.AUTO_DEPLOYMENT, AutoDeploymentRule, where=where, limit=limit, offset=offset
        )

    async def list_update_deployments(
        self, *, collection_id: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[UpdateDeployment]:
        where: list[Clause] = (
            [Eq("TargetCollectionID", validate_collection_id(collection_id))]
            if collection_id
            else []
        )
        return await self._query(
            ent.UPDATE_DEPLOYMENT, UpdateDeployment, where=where, limit=limit, offset=offset
        )

    async def list_application_deployments(
        self,
        *,
        collection_id: str | None = None,
        name_contains: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[AppDeployment]:
        where: list[Clause] = []
        if collection_id:
            where.append(Eq("TargetCollectionID", validate_collection_id(collection_id)))
        if name_contains:
            where.append(Contains("ApplicationName", name_contains))
        return await self._query(
            ent.APP_DEPLOYMENT, AppDeployment, where=where, limit=limit, offset=offset
        )

    async def list_security_scopes(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[SecurityScope]:
        return await self._query(ent.SECURITY_SCOPE, SecurityScope, limit=limit, offset=offset)

    async def list_alerts(self, *, limit: int | None = None, offset: int = 0) -> Page[SiteAlert]:
        return await self._query(ent.ALERT, SiteAlert, limit=limit, offset=offset)

    async def list_folders(
        self, *, object_type: int | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[Folder]:
        where: list[Clause] = [Eq("ObjectType", object_type)] if object_type is not None else []
        return await self._query(ent.FOLDER, Folder, where=where, limit=limit, offset=offset)

    async def list_client_operations(
        self, *, collection_id: str | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[ClientOperation]:
        where: list[Clause] = (
            [Eq("CollectionID", validate_collection_id(collection_id))] if collection_id else []
        )
        return await self._query(
            ent.CLIENT_OPERATION, ClientOperation, where=where, limit=limit, offset=offset
        )

    async def get_device_network(
        self, resource_id: int, *, all_adapters: bool = False
    ) -> Page[NetworkAdapter]:
        # IPEnabled cannot be used in $filter (the site answers 404), so it is applied here.
        page = await self._query(
            ent.INV_NETWORK,
            NetworkAdapter,
            where=[Eq("ResourceID", validate_id(resource_id))],
            limit=50,
        )
        if not all_adapters:
            page.items = [a for a in page.items if a.ip_enabled]
            page.count = len(page.items)
        return page

    async def get_device_console_usage(self, resource_id: int) -> ConsoleUsage:
        page = await self._query(
            ent.INV_CONSOLE_USAGE,
            ConsoleUsage,
            where=[Eq("ResourceID", validate_id(resource_id))],
            limit=1,
        )
        if not page.items:
            raise NotFoundError(f"No console usage inventory for device {resource_id}.")
        return page.items[0]

    async def get_device_security(self, resource_id: int) -> DeviceSecurity:
        rid = validate_id(resource_id)
        tpm = (await self._inventory(ent.INV_TPM, rid) or [{}])[0]
        volumes = await self._inventory(ent.INV_VOLUME, rid)
        if not tpm and not volumes:
            raise NotFoundError(f"No security inventory for device {rid}.")
        return DeviceSecurity(
            resource_id=rid,
            tpm_present=bool(tpm),
            tpm_enabled=tpm.get("IsEnabled_InitialValue"),
            tpm_activated=tpm.get("IsActivated_InitialValue"),
            tpm_owned=tpm.get("IsOwned_InitialValue"),
            tpm_version=tpm.get("SpecVersion"),
            tpm_manufacturer=tpm.get("ManufacturerVersionInfo"),
            encryptable_volumes=len(volumes),
            inventory_time=tpm.get("TimeStamp"),
        )

    async def _device_names(self, resource_ids: list[int]) -> dict[int, str | None]:
        names: dict[int, str | None] = {}
        for start in range(0, len(resource_ids), 50):  # keeps the $filter URL short
            chunk = resource_ids[start : start + 50]
            data = await self._c.get(
                ent.DEVICE_ACTIVITY.path,
                build_params(
                    ent.DEVICE_ACTIVITY,
                    select=["ResourceID", "Name"],
                    where=[AnyOf(tuple(Eq("ResourceID", validate_id(i)) for i in chunk))],
                    top=len(chunk),
                    max_top=len(chunk),
                ),
            )
            names |= {r["ResourceID"]: r.get("Name") for r in _rows(data) if "ResourceID" in r}
        return names

    async def find_devices_with_software(
        self, product: str, *, limit: int | None = None
    ) -> list[SoftwareHit]:
        limit = min(limit or 25, 50)
        data = await self._c.get(
            ent.INV_SOFTWARE.path,
            build_params(
                ent.INV_SOFTWARE,
                select=["ResourceID", "ProductName", "ProductVersion"],
                where=[Contains("ProductName", product)],
                top=limit,
                max_top=50,
            ),
        )
        rows = [r for r in _rows(data) if isinstance(r.get("ResourceID"), int)]
        names = await self._device_names(sorted({r["ResourceID"] for r in rows}))
        return [
            SoftwareHit(
                resource_id=r["ResourceID"],
                device_name=names.get(r["ResourceID"]),
                product=r.get("ProductName"),
                version=r.get("ProductVersion"),
            )
            for r in rows
        ]

    async def find_devices_by_mac(self, mac: str) -> list[SoftwareHit]:
        digits = re.sub(r"[:\-]", "", mac)
        if not re.fullmatch(r"[0-9A-Fa-f]{12}", digits):
            raise ValidationFailure("mac must be 12 hex digits, e.g. 00:15:5D:00:00:01.")
        norm = ":".join(digits[i : i + 2] for i in range(0, 12, 2)).upper()
        data = await self._c.get(
            ent.INV_NETWORK.path,
            build_params(
                ent.INV_NETWORK,
                select=["ResourceID", "MACAddress"],
                where=[Eq("MACAddress", norm)],
                top=20,
                max_top=20,
            ),
        )
        ids = sorted({r["ResourceID"] for r in _rows(data) if isinstance(r.get("ResourceID"), int)})
        names = await self._device_names(ids)
        return [SoftwareHit(resource_id=i, device_name=names.get(i), product=norm) for i in ids]

    async def _matches_by_name(self, found: dict[int, str]) -> list[InventoryMatch]:
        names = await self._device_names(sorted(found))
        return [
            InventoryMatch(resource_id=i, device_name=names.get(i), value=found[i])
            for i in sorted(found)
        ]

    async def find_devices_by_serial(
        self, serial: str, *, limit: int | None = None, offset: int = 0
    ) -> Page[SerialDevice]:
        # Paged: vendor placeholder serials are shared by hundreds of devices.
        page = await self._query(
            ent.INV_BIOS,
            SerialDevice,
            where=[Eq("SerialNumber", serial.strip())],
            limit=limit,
            offset=offset,
        )
        names = await self._device_names([d.resource_id for d in page.items if d.resource_id])
        for d in page.items:
            d.device_name = names.get(d.resource_id or 0)
        return page

    async def find_devices_by_ip(self, address: str) -> list[InventoryMatch]:
        try:
            wanted = ipaddress.ip_address(address.strip())
        except ValueError:
            raise ValidationFailure("address must be an IPv4 or IPv6 address.") from None
        rows, cut = await self._scan(
            ent.INV_NETWORK,
            ["ResourceID", "IPAddress"],
            where=[Contains("IPAddress", str(wanted))],
            cap=500,
        )
        if cut:
            raise ValidationFailure("Too many adapters match this address to check them all.")
        # IPAddress is one comma-separated string, and "10.0.0.1" is inside "10.0.0.10".
        found = {
            r["ResourceID"]: str(wanted)
            for r in rows
            if str(wanted) in [a.strip().lower() for a in str(r.get("IPAddress")).split(",")]
        }
        return await self._matches_by_name(found)

    async def find_devices_by_model(
        self, model: str, *, limit: int | None = None, offset: int = 0
    ) -> Page[ModelDevice]:
        page = await self._query(
            ent.INV_SYSTEM,
            ModelDevice,
            where=[Contains("Model", model)],
            limit=limit,
            offset=offset,
        )
        names = await self._device_names([d.resource_id for d in page.items if d.resource_id])
        for d in page.items:
            d.device_name = names.get(d.resource_id or 0)
        return page

    async def hardware_model_report(self) -> HardwareModelReport:
        rows, cut = await self._scan(
            ent.INV_SYSTEM, ["ResourceID", "Manufacturer", "Model"], cap=20000
        )
        per_device = {r["ResourceID"]: (r.get("Manufacturer"), r.get("Model")) for r in rows}
        counts = Counter(per_device.values()).most_common()
        return HardwareModelReport(
            models=[ModelCount(manufacturer=a, model=b, devices=n) for (a, b), n in counts],
            devices=len(per_device),
            truncated=cut,
        )

    async def _software_rows(self, product: str) -> tuple[list[dict[str, Any]], bool]:
        return await self._scan(
            ent.INV_SOFTWARE,
            ["ResourceID", "ProductName", "ProductVersion"],
            where=[Contains("ProductName", product)],
            cap=20000,
        )

    async def software_version_report(self, product: str) -> SoftwareVersionReport:
        rows, cut = await self._software_rows(product)
        seen = {(r.get("ProductName"), r.get("ProductVersion"), r["ResourceID"]) for r in rows}
        counts = Counter((name, version) for name, version, _ in seen).most_common()
        return SoftwareVersionReport(
            versions=[VersionCount(product=a, version=b, devices=n) for (a, b), n in counts],
            devices=len({device for *_, device in seen}),
            truncated=cut,
        )

    async def _missing(
        self, having: tuple[list[dict[str, Any]], bool], limit: int | None, offset: int
    ) -> MissingDevices:
        """Clients with hardware inventory whose ResourceID is not among ``having``."""
        rows, cut = having
        clients, cut_clients = await self._scan(
            ent.COMBINED_DEVICE,
            ["ResourceID", "Name"],
            where=[Eq("IsClient", True)],
            cap=20000,
        )
        inventory, cut_inventory = await self._scan(ent.INV_SYSTEM, ["ResourceID"], cap=20000)
        if cut or cut_clients or cut_inventory:
            # A partial list would report devices as missing something they have.
            raise ValidationFailure("Too many rows to compare reliably on this site.")
        reported = {r["ResourceID"] for r in inventory}
        base = {r["ResourceID"]: r.get("Name") for r in clients if r["ResourceID"] in reported}
        missing = sorted(set(base) - {r["ResourceID"] for r in rows})
        limit = min(limit or 25, 200)
        page = missing[offset : offset + limit]
        return MissingDevices(
            items=[DeviceName(resource_id=i, device_name=base[i]) for i in page],
            total=len(missing),
            checked=len(base),
            has_more=offset + limit < len(missing),
        )

    async def find_devices_without_software(
        self, product: str, *, limit: int | None = None, offset: int = 0
    ) -> MissingDevices:
        return await self._missing(await self._software_rows(product), limit, offset)

    async def find_devices_without_tpm(
        self, *, limit: int | None = None, offset: int = 0
    ) -> MissingDevices:
        having = await self._scan(ent.INV_TPM, ["ResourceID"], cap=20000)
        return await self._missing(having, limit, offset)

    async def list_devices_low_disk(
        self, *, free_mb_below: int = 10240, limit: int | None = None
    ) -> list[LowDiskDevice]:
        limit = min(limit or 25, 50)
        if not 1 <= free_mb_below <= 100_000_000:
            raise ValidationFailure("free_mb_below must be between 1 and 100000000.")
        data = await self._c.get(
            ent.INV_DISK.path,
            build_params(
                ent.INV_DISK,
                select=["ResourceID", "DeviceID", "FreeSpace", "Size"],
                where=[Eq("DriveType", 3), Lt("FreeSpace", free_mb_below)],
                top=limit,
                max_top=50,
            ),
        )
        rows = [r for r in _rows(data) if isinstance(r.get("ResourceID"), int)]
        names = await self._device_names(sorted({r["ResourceID"] for r in rows}))
        return [
            LowDiskDevice(
                resource_id=r["ResourceID"],
                device_name=names.get(r["ResourceID"]),
                drive=r.get("DeviceID"),
                free_mb=r.get("FreeSpace"),
                size_mb=r.get("Size"),
            )
            for r in rows
        ]

    async def get_fleet_summary(self) -> FleetSummary:
        """Counts by OS, OS build and client version over up to 5000 devices."""
        cap = 5000
        rows, cut = await self._scan(
            ent.DEVICE_ACTIVITY, ["IsClient", "DeviceOS", "DeviceOSBuild", "ClientVersion"], cap=cap
        )

        def tally(key: str) -> dict[str, int]:
            out: dict[str, int] = {}
            for r in rows:
                label = str(r.get(key) or "unknown")
                out[label] = out.get(label, 0) + 1
            return dict(sorted(out.items(), key=lambda kv: -kv[1])[:30])

        with_client = sum(1 for r in rows if r.get("IsClient"))
        return FleetSummary(
            devices=len(rows),
            with_client=with_client,
            without_client=len(rows) - with_client,
            by_os=tally("DeviceOS"),
            by_os_build=tally("DeviceOSBuild"),
            by_client_version=tally("ClientVersion"),
            truncated=cut,
            notice=f"Only the first {cap} devices were counted." if cut else None,
        )

    async def get_devices(self, names: list[str]) -> DeviceBatch:
        wanted = {n.strip().lower(): n.strip() for n in names if n.strip()}
        if not 1 <= len(wanted) <= 50:
            raise ValidationFailure("Provide between 1 and 50 device names.")
        rows, cut = await self._scan(
            ent.DEVICE,
            sorted(ent.DEVICE.fields),
            where=[AnyOf(tuple(Eq("Name", n) for n in wanted.values()))],
            cap=self._s.max_page_size,
        )
        devices = [Device.model_validate(r) for r in rows]
        devices = [d for d in devices if (d.name or "").lower() in wanted]
        found = {(d.name or "").lower() for d in devices}
        return DeviceBatch(
            devices=devices,
            not_found=[n for key, n in wanted.items() if key not in found],
            notice="Too many records; the list is partial." if cut else None,
        )

    async def compare_devices(self, first_name: str, second_name: str) -> DeviceComparison:
        first = await self.get_device(name=first_name)
        second = await self.get_device(name=second_name)
        complete = True
        collections: list[set[str]] = []
        software: list[dict[str, set[str]]] = []
        for device in (first, second):
            member_of = await self.get_device_collections(device.resource_id)
            complete &= len(member_of) < self._s.max_page_size
            collections.append({f"{c.collection_id} {c.name}" for c in member_of})
            rows, cut = await self._scan(
                ent.INV_SOFTWARE,
                ["ProductName", "ProductVersion"],
                where=[Eq("ResourceID", device.resource_id)],
                cap=2000,
            )
            complete &= not cut
            products: dict[str, set[str]] = {}
            for row in rows:
                if row.get("ProductName"):
                    versions = products.setdefault(str(row["ProductName"]), set())
                    versions.add(str(row.get("ProductVersion") or ""))
            software.append(products)
        a, b = software
        one, two = first.model_dump(), second.model_dump()
        only_a, only_b = sorted(a.keys() - b.keys()), sorted(b.keys() - a.keys())
        changed = [
            SoftwareDifference(name=n, first=sorted(a[n]), second=sorted(b[n]))
            for n in sorted(a.keys() & b.keys())
            if a[n] != b[n]
        ]
        notes = []
        if not (a and b):
            complete = False
            notes.append("A device has no software inventory visible.")
        if max(len(only_a), len(only_b), len(changed)) > 200:
            complete = False
            notes.append("Software lists are cut at 200.")
        if not complete and not notes:
            notes.append("A collection or software list was cut; differences may be wrong.")
        return DeviceComparison(
            first=first,
            second=second,
            different_fields=sorted(k for k in one if one[k] != two[k]),
            collections_only_first=sorted(collections[0] - collections[1]),
            collections_only_second=sorted(collections[1] - collections[0]),
            software_only_first=only_a[:200],
            software_only_second=only_b[:200],
            software_versions_differ=changed[:200],
            complete=complete,
            notice=" ".join(notes) or None,
        )

    async def find_duplicate_devices(self) -> DuplicateDevices:
        """Device records sharing a name (case-insensitive)."""
        cap = 5000
        fields = ["ResourceID", "Name", "IsClient", "IsActive", "LastActiveTime", "LastLogonUser"]
        rows, cut = await self._scan(ent.DEVICE_ACTIVITY, fields, cap=cap)
        by_name: dict[str, list[StaleDevice]] = {}
        for row in rows:
            if row.get("Name"):
                record = StaleDevice.model_validate(row)
                by_name.setdefault(str(row["Name"]).lower(), []).append(record)
        groups = [
            DuplicateDevice(name=records[0].name or key, records=records)
            for key, records in sorted(by_name.items())
            if len(records) > 1
        ]
        notice = None
        if cut:
            notice = f"Only the first {cap} devices were checked."
        elif len(groups) > self._s.max_page_size:
            notice = f"Showing {self._s.max_page_size} of {len(groups)} duplicated names."
        return DuplicateDevices(
            groups=groups[: self._s.max_page_size],
            devices_scanned=len(rows),
            truncated=notice is not None,
            notice=notice,
        )

    async def compare_collections(
        self, first_id: str, second_id: str, *, limit: int | None = None
    ) -> CollectionComparison:
        limit = min(limit or self._s.default_page_size, self._s.max_page_size)
        cap = 5000
        collections, members = [], []
        for cid in (first_id, second_id):
            collections.append(await self.get_collection(cid))
            rows, cut = await self._scan(
                ent.COLLECTION_MEMBER,
                sorted(ent.COLLECTION_MEMBER.fields),
                where=[Eq("CollectionID", validate_collection_id(cid))],
                cap=cap,
            )
            if cut:  # a diff over a partial list would report false differences
                raise ValidationFailure(f"Collection {cid} has more than {cap} members.")
            found = (CollectionMember.model_validate(r) for r in rows)
            members.append({m.resource_id: m for m in found})
        a, b = members
        only_a = [a[i] for i in sorted(a.keys() - b.keys())]
        only_b = [b[i] for i in sorted(b.keys() - a.keys())]
        return CollectionComparison(
            first=collections[0],
            second=collections[1],
            in_both=len(a.keys() & b.keys()),
            only_first_count=len(only_a),
            only_second_count=len(only_b),
            only_first=only_a[:limit],
            only_second=only_b[:limit],
            notice=(
                f"Member lists are cut at {limit}; counts are complete."
                if max(len(only_a), len(only_b)) > limit
                else None
            ),
        )

    async def list_empty_collections(
        self, *, collection_type: int | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[Collection]:
        where: list[Clause] = [Eq("MemberCount", 0)]
        if collection_type is not None:
            where.append(Eq("CollectionType", collection_type))
        return await self._query(
            ent.COLLECTION, Collection, where=where, limit=limit, offset=offset
        )

    async def list_unused_applications(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[Application]:
        where: list[Clause] = [Eq("NumberOfDeployments", 0), Eq("IsExpired", False)]
        return await self._query(
            ent.APPLICATION, Application, where=where, limit=limit, offset=offset
        )

    async def list_failed_deployments(
        self, *, limit: int | None = None, offset: int = 0
    ) -> Page[Deployment]:
        return await self._query(
            ent.DEPLOYMENT,
            Deployment,
            where=[Gt("NumberErrors", 0)],
            limit=limit,
            offset=offset,
        )

    async def list_upcoming_deadlines(self, days: int = 14) -> Deadlines:
        if not 1 <= days <= 365:
            raise ValidationFailure("days must be between 1 and 365.")
        now = datetime.now(UTC)
        items: list[Deadline] = []
        truncated = False
        for kind, entity in (
            ("application", ent.APP_DEPLOYMENT),
            ("software_update", ent.UPDATE_DEPLOYMENT),
        ):
            rows, cut = await self._scan(
                entity,
                sorted(entity.fields),
                where=[
                    Gt("EnforcementDeadline", now),
                    Lt("EnforcementDeadline", now + timedelta(days=days)),
                ],
                cap=1000,
            )
            truncated |= cut
            items += [
                Deadline(
                    kind=kind,
                    assignment_id=r.get("AssignmentID"),
                    name=r.get("AssignmentName"),
                    collection_id=r.get("TargetCollectionID"),
                    deadline=str(r.get("EnforcementDeadline")),
                )
                for r in rows
                if r.get("Enabled") is not False
            ]
        items.sort(key=lambda d: d.deadline)
        truncated |= len(items) > self._s.max_page_size
        return Deadlines(
            items=items[: self._s.max_page_size],
            truncated=truncated,
            notice="The list is partial; use a smaller number of days." if truncated else None,
        )

    async def get_device_deployments(self, resource_id: int) -> DeviceDeployments:
        rid = validate_id(resource_id)
        collections = await self.get_device_collections(rid)
        ids = [c.collection_id for c in collections]
        deployments, truncated = await self._deployments_for(ids)
        return DeviceDeployments(
            resource_id=rid,
            collections_checked=len(ids),
            deployments=deployments,
            truncated=truncated,
            notice="The list is partial." if truncated else None,
        )

    async def _deployments_for(self, ids: list[str]) -> tuple[list[Deployment], bool]:
        """Newest first deployments targeted at any of the collections, and whether cut."""
        truncated = len(ids) >= self._s.max_page_size
        found: list[Deployment] = []
        for start in range(0, len(ids), 40):  # keeps the $filter URL short
            rows, cut = await self._scan(
                ent.DEPLOYMENT,
                sorted(ent.DEPLOYMENT.fields),
                where=[AnyOf(tuple(Eq("CollectionID", i) for i in ids[start : start + 40]))],
                cap=1000,
            )
            truncated |= cut
            found += [Deployment.model_validate(r) for r in rows]
        found.sort(key=lambda d: d.deployment_time or "", reverse=True)
        truncated |= len(found) > self._s.max_page_size
        return found[: self._s.max_page_size], truncated

    async def get_device_timeline(
        self, resource_id: int, *, limit: int | None = None
    ) -> DeviceTimeline:
        limit = min(limit or self._s.default_page_size, self._s.max_page_size)
        device = await self.get_device(resource_id=resource_id)
        rid = device.resource_id
        events: list[TimelineEvent] = []
        unavailable: list[str] = []

        def add(time: Any, event: str, detail: str | None = None) -> None:
            if time:
                events.append(TimelineEvent(time=str(time), event=event, detail=detail))

        # AD stamp of the computer account; unrelated to the last logon user
        add(device.last_logon_timestamp, "ad_last_logon")
        try:
            data = await self._c.get(
                entity_key_path(ent.DEVICE, rid),
                build_params(ent.DEVICE, select=["CreationDate"]),
            )
            add((_rows(data) or [{}])[0].get("CreationDate"), "record_created")
        except SccmMcpError:
            unavailable.append("record creation date")
        try:
            status = await self.get_client_status(rid)
            add(status.last_active_time, "client_last_active")
            add(status.last_policy_request, "last_policy_request")
            add(status.last_ddr, "last_heartbeat")
            add(status.last_hardware_scan, "last_hardware_scan")
            add(status.last_software_scan, "last_software_scan")
        except SccmMcpError:
            unavailable.append("client health")
        try:
            os_rows = await self._inventory(ent.INV_OS, rid)
            if not os_rows:
                unavailable.append("operating system inventory")
            for row in os_rows[:1]:
                add(row.get("InstallDate"), "os_installed", row.get("Caption"))
                add(row.get("LastBootUpTime"), "last_boot")
        except SccmMcpError:
            unavailable.append("operating system inventory")
        software_cut = False
        try:
            software, software_cut = await self._scan(
                ent.INV_SOFTWARE,
                ["ProductName", "ProductVersion", "InstallDate"],
                where=[Eq("ResourceID", rid)],
                cap=2000,
            )
            if not software:
                unavailable.append("software inventory")
            for row in software:
                label = f"{row.get('ProductName')} {row.get('ProductVersion') or ''}".strip()
                add(row.get("InstallDate"), "software_installed", label[:200])
        except SccmMcpError:
            unavailable.append("software inventory")
        events.sort(key=lambda e: e.time, reverse=True)
        return DeviceTimeline(
            resource_id=rid,
            name=device.name,
            events=events[:limit],
            truncated=software_cut or len(events) > limit,
            unavailable=unavailable,
        )

    async def list_unused_collections(
        self, *, collection_type: int | None = None, limit: int | None = None, offset: int = 0
    ) -> Page[Collection]:
        """Collections that nothing checked here refers to."""
        limit = min(limit or self._s.default_page_size, self._s.max_page_size)
        used: set[str] = set()
        silent: list[str] = []
        for entity, field in (
            (ent.DEPLOYMENT, "CollectionID"),
            (ent.COLLECTION_DEPENDENCY, "SourceCollectionID"),
            (ent.BASELINE_ASSIGNMENT, "TargetCollectionID"),
            (ent.AUTO_DEPLOYMENT, "CollectionID"),
        ):
            rows, cut = await self._scan(entity, [field], cap=20000)
            if cut:  # a partial list would report used collections as unused
                raise ValidationFailure(f"{entity.path} is too large to check completely.")
            if not rows:
                silent.append(entity.path.split("/")[-1])
            used |= {str(r[field]) for r in rows if r.get(field)}
        where: list[Clause] = [Eq("IsBuiltIn", False)]
        if collection_type is not None:
            where.append(Eq("CollectionType", collection_type))
        rows, cut = await self._scan(
            ent.COLLECTION, sorted(ent.COLLECTION.fields), where=where, cap=20000
        )
        if cut:
            raise ValidationFailure("Too many collections to check completely.")
        unused = [Collection.model_validate(r) for r in rows]
        unused = [c for c in unused if c.collection_id not in used]
        items = unused[offset : offset + limit]
        more = offset + len(items) < len(unused)
        return Page[Collection](
            items=items,
            count=len(items),
            offset=offset,
            truncated=more,
            next_offset=offset + len(items) if more else None,
            notice=" ".join(
                ([f"{len(unused)} unused collections in total."] if more else [])
                + (
                    [f"No rows visible in {', '.join(silent)}: none exist, or no rights."]
                    if silent
                    else []
                )
            )
            or None,
        )

    async def get_site_health(self) -> SiteHealth:
        unavailable: list[str] = []

        async def section(label: str, make: Any, *, may_be_empty: bool = False) -> list[Any]:
            try:
                found = await make()
            except SccmMcpError:
                unavailable.append(label)
                return []
            items = found if isinstance(found, list) else found.items
            partial = not isinstance(found, list) and found.truncated
            # out-of-scope objects look like an empty list; a cut list may hide problems
            if partial or (not items and not may_be_empty):
                unavailable.append(label)
            return list(items)

        most = self._s.max_page_size

        async def all_components() -> list[ComponentStatus]:
            rows, cut = await self._scan(
                ent.COMPONENT_STATUS,
                sorted(ent.COMPONENT_STATUS.fields),
                where=[Eq("TallyInterval", _SINCE_MIDNIGHT)],
            )
            if cut:
                unavailable.append("components")
            return [ComponentStatus.model_validate(r) for r in rows]

        components = await section("components", all_components)
        systems = await section("site systems", lambda: self.list_site_systems(limit=most))
        alerts = await section("alerts", lambda: self.list_alerts(limit=most), may_be_empty=True)
        sync = await section("update sync", self.get_update_sync_status)
        bad_components = [c for c in components if c.status]
        bad_systems = [s for s in systems if s.status]
        active = [a for a in alerts if a.state == 0]
        failing = any(s.last_error_code for s in sync)
        problems = bool(bad_components or bad_systems or active or failing)
        return SiteHealth(
            healthy=False if problems else (None if unavailable else True),
            components_with_problems=bad_components,
            site_systems_with_problems=bad_systems,
            active_alerts=active,
            update_sync=sync,
            unavailable=unavailable,
        )

    async def get_collection(self, collection_id: str) -> Collection:
        page = await self._query(
            ent.COLLECTION,
            Collection,
            where=[Eq("CollectionID", validate_collection_id(collection_id))],
            limit=1,
        )
        if not page.items:
            raise NotFoundError(f"No collection with ID {collection_id}.")
        return page.items[0]

    async def collection_rules(self, collection_id: str) -> list[dict[str, Any]]:
        """Membership rules of a collection (lazy property; only this URL form returns it)."""
        cid = validate_collection_id(collection_id)
        rows = _rows(await self._c.get(f"wmi/SMS_Collection('{cid}')/CollectionRules", {}))
        rules = rows[0].get("CollectionRules") if rows else None
        return [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []

    async def get_collection_rules(
        self, collection_id: str, *, limit: int | None = None, offset: int = 0
    ) -> CollectionRules:
        coll = await self.get_collection(collection_id)
        limit = min(limit or self._s.default_page_size, self._s.max_page_size)
        raw = await self.collection_rules(coll.collection_id)
        window = raw[offset : offset + limit]
        items = [_rule(r) for r in window]
        more = offset + len(window) < len(raw)
        relations = []
        for dep_id, kind in (await self.collection_dependents(coll.collection_id))[
            : self._s.max_page_size
        ]:
            dep = await self.get_collection(dep_id)
            label = _RELATIONS.get(kind, f"type_{kind}")
            relations.append(
                CollectionRelation(collection_id=dep_id, name=dep.name, relation=label)
            )
        return CollectionRules(
            collection_id=coll.collection_id,
            name=coll.name,
            limiting_collection_id=coll.limiting_collection_id,
            rules=Page[CollectionRule](
                items=items,
                count=len(items),
                offset=offset,
                truncated=more,
                next_offset=offset + len(items) if more else None,
                notice=(
                    f"Rules truncated at {limit}; call again with offset={offset + len(items)}."
                    if more
                    else None
                ),
            ),
            used_by=relations,
        )

    async def collection_dependents(self, collection_id: str) -> list[tuple[str, int]]:
        """(collection ID, relationship) of collections limited to / including / excluding this one."""
        ce = ent.COLLECTION_DEPENDENCY
        where: list[Clause] = [Eq("SourceCollectionID", validate_collection_id(collection_id))]
        data = await self._c.get(
            ce.path,
            build_params(ce, select=sorted(ce.fields), where=where, top=self._s.max_page_size),
        )
        return [
            (str(r["DependentCollectionID"]), int(r["RelationshipType"]))
            for r in _rows(data)
            if "DependentCollectionID" in r and "RelationshipType" in r
        ]

    async def members_among(self, collection_id: str, resource_ids: list[int]) -> set[int]:
        """Which of ``resource_ids`` are currently members (one small query per ID)."""
        found: set[int] = set()
        for rid in resource_ids:
            where: list[Clause] = [
                Eq("CollectionID", validate_collection_id(collection_id)),
                Eq("ResourceID", validate_id(rid)),
            ]
            page = await self._query(ent.COLLECTION_MEMBER, CollectionMember, where=where, limit=1)
            if page.items:
                found.add(rid)
        return found

    async def _inventory(self, entity: Entity, rid: int, *extra: Clause) -> list[dict[str, Any]]:
        where: list[Clause] = [Eq("ResourceID", rid), *extra]
        data = await self._c.get(
            entity.path, build_params(entity, select=sorted(entity.fields), where=where, top=50)
        )
        return _rows(data)

    async def get_device_hardware(self, resource_id: int) -> DeviceHardware:
        rid = validate_id(resource_id)
        # Sequential on purpose: one connection at a time keeps Negotiate handshakes simple.
        system = (await self._inventory(ent.INV_SYSTEM, rid) or [{}])[0]
        os_ = (await self._inventory(ent.INV_OS, rid) or [{}])[0]
        if not system and not os_:
            raise NotFoundError(f"No hardware inventory for device {rid}.")
        bios = (await self._inventory(ent.INV_BIOS, rid) or [{}])[0]
        cpus = await self._inventory(ent.INV_CPU, rid)
        mem = (await self._inventory(ent.INV_MEMORY, rid) or [{}])[0]
        disks = await self._inventory(ent.INV_DISK, rid, Eq("DriveType", 3))  # 3 = local disk
        scan = (await self._inventory(ent.INV_SCAN, rid) or [{}])[0]

        def total(key: str) -> int | None:
            vals = [c[key] for c in cpus if isinstance(c.get(key), int)]
            return sum(vals) if vals else None

        kb = mem.get("TotalPhysicalMemory")
        return DeviceHardware(
            resource_id=rid,
            manufacturer=system.get("Manufacturer"),
            model=system.get("Model"),
            system_type=system.get("SystemType"),
            serial_number=bios.get("SerialNumber"),
            bios_version=bios.get("SMBIOSBIOSVersion"),
            bios_release_date=bios.get("ReleaseDate"),
            os_caption=os_.get("Caption"),
            os_version=os_.get("Version"),
            os_build=os_.get("BuildNumber"),
            os_install_date=os_.get("InstallDate"),
            last_boot_time=os_.get("LastBootUpTime"),
            cpu_name=cpus[0].get("Name") if cpus else None,
            cpu_cores=total("NumberOfCores"),
            cpu_logical_processors=total("NumberOfLogicalProcessors"),
            memory_mb=kb // 1024 if isinstance(kb, int) else None,
            disks=[
                Disk(
                    drive=d.get("DeviceID"),
                    file_system=d.get("FileSystem"),
                    volume_name=d.get("VolumeName"),
                    size_mb=d.get("Size"),
                    free_mb=d.get("FreeSpace"),
                )
                for d in disks[: self._s.max_page_size]
            ],
            last_hardware_scan=scan.get("LastHardwareScan"),
        )

    async def get_device_software(
        self,
        resource_id: int,
        *,
        name_contains: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[InstalledSoftware]:
        where: list[Clause] = [Eq("ResourceID", validate_id(resource_id))]
        if name_contains:
            where.append(Contains("ProductName", name_contains))
        return await self._query(
            ent.INV_SOFTWARE, InstalledSoftware, where=where, limit=limit, offset=offset
        )

    async def get_primary_users(self, resource_id: int) -> list[PrimaryUser]:
        rid = validate_id(resource_id)
        ce = ent.COMBINED_DEVICE
        data = await self._c.get(
            ce.path,
            build_params(ce, select=sorted(ce.fields), where=[Eq("ResourceID", rid)], top=1),
        )
        rows = _rows(data)
        if not rows:
            raise NotFoundError(f"No device with ID {rid}.")
        raw = rows[0].get("PrimaryUser") or ""
        return [PrimaryUser(user_name=u.strip()) for u in str(raw).split(",") if u.strip()]


def _logon_name(username: str | None) -> str | None:
    """user@REALM.EXAMPLE -> REALM\\user (the form ConfigMgr stores); DOMAIN\\user is kept."""
    if not username:
        return None
    if "\\" in username:
        return username
    user, _, realm = username.partition("@")
    return f"{realm.split('.')[0].upper()}\\{user}" if realm else None


_SINCE_MIDNIGHT = "0001128000100008"
_GUID = re.compile(r"\{?[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}?")
_DEPLOYMENT_KINDS = {1: "application", 5: "software_update"}
# Observed live: 2 = required (missing), 3 = installed; 0/1 are from the SDK documentation.
_UPDATE_CODES = {"unknown": 0, "not_required": 1, "required": 2, "installed": 3}
_UPDATE_READ_CAP = 1000
_RELATIONS = {1: "limited_to", 2: "include", 3: "exclude"}
_RULE_TYPES = {
    "SMS_CollectionRuleDirect": "direct",
    "SMS_CollectionRuleQuery": "query",
    "SMS_CollectionRuleIncludeCollection": "include",
    "SMS_CollectionRuleExcludeCollection": "exclude",
}


def _rule(r: dict[str, Any]) -> CollectionRule:
    kind = str(r.get("@odata.type", "")).rsplit(".", 1)[-1]
    rid = r.get("ResourceID")
    return CollectionRule(
        rule_type=_RULE_TYPES.get(kind, f"other:{kind}"),
        name=r.get("RuleName"),
        resource_id=rid if isinstance(rid, int) else None,
        collection_id=r.get("IncludeCollectionID") or r.get("ExcludeCollectionID"),
        query_expression=r.get("QueryExpression"),
    )


def _rows(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        raise NotFoundError("Unexpected AdminService response shape.")
    value = data.get("value")
    if isinstance(value, list):
        return [r for r in value if isinstance(r, dict)]
    return [data] if data else []
