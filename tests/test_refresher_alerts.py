"""Tests for the new baseline-diff alert checks in refresher.evaluate_alerts."""
from unittest import mock

import pytest

from azure_inspect.cache import DataCache
from azure_inspect.config import AzureConfig, ProxmoxConfig
from azure_inspect.models import ProxmoxGuest, ProxmoxNodeStatus, RoleAssignment
from azure_inspect import refresher


@pytest.fixture
def cache(tmp_path):
    return DataCache(db_path=tmp_path / "test.db")


@pytest.fixture
def cfg():
    return AzureConfig(tenant_id="t", client_id="c", client_secret="s", subscription_id="sub-12345678")


@pytest.fixture
def pve_cfg():
    return ProxmoxConfig(host="192.168.1.200", node="karuga", token_id="r", token_secret="s")


def _patched(cache, cfg, roles=(), resource_groups=(), daily=()):
    """Run evaluate_alerts with the slow/unrelated checks neutralised."""
    cache.set("costs_daily", list(daily))
    return mock.patch.multiple(
        "azure_inspect.refresher",
        list_resource_groups=mock.Mock(return_value=list(resource_groups)),
        list_role_assignments=mock.Mock(return_value=list(roles)),
    )


def test_rbac_change_seeds_baseline_without_alerting(cache, cfg):
    roles = [RoleAssignment(role="Reader", principal_id="p1", scope="subscription")]
    with _patched(cache, cfg, roles=roles), mock.patch("azure_inspect.refresher.alerts.alert") as m:
        refresher.evaluate_alerts(cache, cfg)
    assert cache.value("rbac_baseline") is not None
    assert not any(c.args[0].startswith("rbac_") for c in m.call_args_list)


def test_rbac_change_alerts_on_addition_and_removal(cache, cfg):
    baseline_roles = [RoleAssignment(role="Reader", principal_id="p1", scope="subscription")]
    with _patched(cache, cfg, roles=baseline_roles), mock.patch("azure_inspect.refresher.alerts.alert"):
        refresher.evaluate_alerts(cache, cfg)  # seeds baseline

    new_roles = [RoleAssignment(role="Owner", principal_id="p2", scope="subscription")]
    with _patched(cache, cfg, roles=new_roles), mock.patch("azure_inspect.refresher.alerts.alert") as m:
        refresher.evaluate_alerts(cache, cfg)

    keys = [c.args[0] for c in m.call_args_list]
    assert any(k.startswith("rbac_added:Owner:p2") for k in keys)
    assert any(k.startswith("rbac_removed:Reader:p1") for k in keys)


def test_proxmox_unreachable_alerts(cache, cfg, pve_cfg):
    with _patched(cache, cfg), \
         mock.patch("azure_inspect.refresher.get_node_status", side_effect=RuntimeError("timeout")), \
         mock.patch("azure_inspect.refresher.list_guests", return_value=[]), \
         mock.patch("azure_inspect.refresher.alerts.alert") as m:
        refresher.evaluate_alerts(cache, cfg, pve_cfg)
    assert any(c.args[0] == "proxmox_unreachable" for c in m.call_args_list)


def test_proxmox_guest_down_alerts_on_transition(cache, cfg, pve_cfg):
    running = ProxmoxGuest(vmid=106, name="OPNSense", type="qemu", status="running",
                            cpu_percent=1.0, mem_used=1, mem_total=2)
    node_status = ProxmoxNodeStatus(node="karuga", status="online", cpu_percent=1.0,
                                     mem_used=1, mem_total=2, disk_used=1, disk_total=2,
                                     uptime_seconds=100, loadavg=(0.1, 0.1, 0.1))
    with _patched(cache, cfg), \
         mock.patch("azure_inspect.refresher.get_node_status", return_value=node_status), \
         mock.patch("azure_inspect.refresher.list_guests", return_value=[running]), \
         mock.patch("azure_inspect.refresher.alerts.alert"):
        refresher.evaluate_alerts(cache, cfg, pve_cfg)  # seeds pve_running_baseline

    stopped = ProxmoxGuest(vmid=106, name="OPNSense", type="qemu", status="stopped",
                            cpu_percent=0.0, mem_used=0, mem_total=2)
    with _patched(cache, cfg), \
         mock.patch("azure_inspect.refresher.get_node_status", return_value=node_status), \
         mock.patch("azure_inspect.refresher.list_guests", return_value=[stopped]), \
         mock.patch("azure_inspect.refresher.alerts.alert") as m:
        refresher.evaluate_alerts(cache, cfg, pve_cfg)

    keys = [c.args[0] for c in m.call_args_list]
    assert "pve_down:qemu:106" in keys


def test_evaluate_alerts_skips_proxmox_checks_when_unconfigured(cache, cfg):
    with _patched(cache, cfg), mock.patch("azure_inspect.refresher.alerts.alert") as m:
        refresher.evaluate_alerts(cache, cfg, pve_cfg=None)
    assert cache.value("pve_running_baseline") is None
    assert not any(c.args[0].startswith("proxmox") or c.args[0].startswith("pve_down") for c in m.call_args_list)
