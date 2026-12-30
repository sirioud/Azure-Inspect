"""Tests for the Proxmox client using a mocked requests layer."""
from unittest import mock

import pytest
import requests

from azure_inspect import proxmox
from azure_inspect.config import ProxmoxConfig


@pytest.fixture
def cfg():
    return ProxmoxConfig(
        host="192.168.1.200", node="karuga",
        token_id="root@pam!azure-inspect", token_secret="s3cret",
    )


def _resp(status_code, payload):
    r = mock.Mock()
    r.status_code = status_code
    r.json.return_value = payload
    r.text = str(payload)
    return r


def test_get_node_status_parses_payload(cfg):
    payload = {"data": {
        "cpu": 0.0213, "memory": {"used": 100, "total": 200},
        "rootfs": {"used": 10, "total": 20}, "uptime": 3600,
        "loadavg": ["0.1", "0.2", "0.3"],
    }}
    with mock.patch("azure_inspect.proxmox.requests.get", return_value=_resp(200, payload)):
        status = proxmox.get_node_status(cfg)
    assert status.node == "karuga"
    assert status.status == "online"
    assert status.cpu_percent == 2.1
    assert status.mem_used == 100 and status.mem_total == 200
    assert status.disk_used == 10 and status.disk_total == 20
    assert status.uptime_seconds == 3600
    assert status.loadavg == (0.1, 0.2, 0.3)


def test_get_node_status_http_error_raises(cfg):
    with mock.patch("azure_inspect.proxmox.requests.get", return_value=_resp(403, {})):
        with pytest.raises(RuntimeError):
            proxmox.get_node_status(cfg)


def test_get_node_status_connection_error_raises(cfg):
    with mock.patch(
        "azure_inspect.proxmox.requests.get",
        side_effect=requests.ConnectionError("unreachable"),
    ):
        with pytest.raises(RuntimeError):
            proxmox.get_node_status(cfg)


def test_list_guests_merges_qemu_and_lxc(cfg):
    qemu = {"data": [{"vmid": 106, "name": "OPNSense", "status": "running",
                       "cpu": 0.01, "mem": 500, "maxmem": 1000}]}
    lxc = {"data": [{"vmid": 101, "name": "enten", "status": "running",
                      "cpu": 0.02, "mem": 300, "maxmem": 600}]}
    with mock.patch(
        "azure_inspect.proxmox.requests.get",
        side_effect=[_resp(200, qemu), _resp(200, lxc)],
    ):
        guests = proxmox.list_guests(cfg)
    assert len(guests) == 2
    assert {g.type for g in guests} == {"qemu", "lxc"}
    assert guests[0].name == "OPNSense" and guests[0].vmid == 106
    assert guests[1].name == "enten" and guests[1].vmid == 101
