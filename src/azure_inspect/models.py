"""Data models returned by the Azure-Inspect inspectors."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class ResourceGroup:
    """An Azure resource group."""

    name: str
    location: str
    provisioning_state: str = "Unknown"
    tags: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_api(cls, payload: dict) -> "ResourceGroup":
        props = payload.get("properties", {})
        return cls(
            name=payload.get("name", ""),
            location=payload.get("location", "unknown"),
            provisioning_state=props.get("provisioningState", "Unknown"),
            tags=payload.get("tags") or {},
        )


@dataclass
class CostSummary:
    """Aggregated cost for a single resource group over a billing period."""

    resource_group: str
    currency: str
    cost: float


@dataclass
class RoleAssignment:
    """A single RBAC role assignment (who has what access, at what scope)."""

    role: str
    principal_id: str
    scope: str = "subscription"


@dataclass
class ComplianceState:
    """A governance gap or posture finding for a resource."""

    resource: str
    resource_type: str
    issue: str
    compliant: bool = False


@dataclass
class ActivityEvent:
    """A single entry from the Azure activity log."""

    event_timestamp: datetime
    operation: str
    resource_group: str
    caller: str
    status: str

    @classmethod
    def from_api(cls, payload: dict) -> "ActivityEvent":
        props = payload.get("properties", {})
        caller = props.get("caller", "unknown")
        try:
            ts = datetime.fromisoformat(payload["eventTimestamp"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            ts = datetime.min.replace(tzinfo=timezone.utc)
        return cls(
            event_timestamp=ts,
            # Azure returns operationName/status as LocalizableString objects
            # {"value": ..., "localizedValue": ...}; unwrap the machine value.
            operation=_localize(props.get("operationName")),
            resource_group=props.get("resourceGroupName", ""),
            caller=caller,
            status=_localize(props.get("status")),
        )


@dataclass
class ProxmoxNodeStatus:
    """Point-in-time health of a Proxmox VE node."""

    node: str
    status: str  # "online" | "unreachable"
    cpu_percent: float
    mem_used: int
    mem_total: int
    disk_used: int
    disk_total: int
    uptime_seconds: int
    loadavg: tuple[float, float, float]

    @classmethod
    def from_api(cls, node: str, payload: dict) -> "ProxmoxNodeStatus":
        mem = payload.get("memory", {})
        disk = payload.get("rootfs", {})
        load = payload.get("loadavg", [0, 0, 0])
        return cls(
            node=node,
            status="online",
            cpu_percent=round(float(payload.get("cpu", 0.0)) * 100, 1),
            mem_used=int(mem.get("used", 0)),
            mem_total=int(mem.get("total", 0)),
            disk_used=int(disk.get("used", 0)),
            disk_total=int(disk.get("total", 0)),
            uptime_seconds=int(payload.get("uptime", 0)),
            loadavg=tuple(float(x) for x in load[:3]) if load else (0.0, 0.0, 0.0),
        )


@dataclass
class ProxmoxGuest:
    """A single VM (qemu) or container (lxc) on a Proxmox node."""

    vmid: int
    name: str
    type: str  # "qemu" | "lxc"
    status: str  # "running" | "stopped" | ...
    cpu_percent: float
    mem_used: int
    mem_total: int

    @classmethod
    def from_api(cls, guest_type: str, payload: dict) -> "ProxmoxGuest":
        return cls(
            vmid=int(payload.get("vmid", 0)),
            name=payload.get("name", "unknown"),
            type=guest_type,
            status=payload.get("status", "unknown"),
            cpu_percent=round(float(payload.get("cpu", 0.0)) * 100, 1),
            mem_used=int(payload.get("mem", 0)),
            mem_total=int(payload.get("maxmem", 0)),
        )


def _localize(value: object) -> str:
    """Unwrap an Azure LocalizableString ({'value':..., 'localizedValue':...})."""
    if isinstance(value, dict):
        return str(value.get("value", value.get("localizedValue", "unknown")))
    return str(value) if value is not None else "unknown"
