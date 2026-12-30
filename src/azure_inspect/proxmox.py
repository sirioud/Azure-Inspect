"""proxmox.py — read-only Proxmox VE client for the local-node monitoring section.

Auth is a Proxmox API token (``PVEAPIToken=<id>=<secret>``), which is a plain
header — no OAuth-style token exchange like the Azure side needs, so this
client is self-contained rather than building on ``_http.py`` (that module is
wired specifically to MSAL/AzureConfig). Same retry/backoff spirit, scaled
down: Proxmox is a single local host, not a rate-limited cloud API.

Proxmox's self-signed web UI certificate is the norm on a homelab node, so
TLS verification defaults off (``ProxmoxConfig.verify_ssl=False``); set
``PROXMOX_VERIFY_SSL=1`` once a real certificate is in place.
"""
from __future__ import annotations

import time
from typing import Any

import requests
import urllib3

from .config import ProxmoxConfig
from .models import ProxmoxGuest, ProxmoxNodeStatus

_RETRY_STATUS = {429, 500, 502, 503, 504}
_MAX_RETRIES = 2
_BACKOFF_BASE = 0.5


def _pve_get(cfg: ProxmoxConfig, path: str) -> Any:
    """GET ``{base_url}{path}`` with token auth and a short retry/backoff.

    Returns the ``data`` field of the Proxmox API envelope (a dict for a
    single-node status call, a list for the qemu/lxc listing calls).

    Raises:
        RuntimeError: on a persistent non-2xx response or a connection failure.
    """
    if not cfg.verify_ssl:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    url = f"{cfg.base_url}{path}"
    attempt = 0
    while True:
        try:
            resp = requests.get(
                url, headers=cfg.auth_header, verify=cfg.verify_ssl, timeout=10,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"GET {path} failed: {exc}") from exc

        if resp.status_code in _RETRY_STATUS and attempt < _MAX_RETRIES:
            attempt += 1
            time.sleep(_BACKOFF_BASE * (2 ** (attempt - 1)))
            continue
        break

    if resp.status_code != 200:
        raise RuntimeError(f"GET {path} failed: {resp.status_code} {resp.text}")
    return resp.json().get("data", {})


def get_node_status(cfg: ProxmoxConfig) -> ProxmoxNodeStatus:
    """Return current CPU/memory/disk/uptime for the configured node.

    Raises:
        RuntimeError: if the node is unreachable or rejects the request.
    """
    payload = _pve_get(cfg, f"/nodes/{cfg.node}/status")
    return ProxmoxNodeStatus.from_api(cfg.node, payload)


def list_guests(cfg: ProxmoxConfig) -> list[ProxmoxGuest]:
    """Return every VM (qemu) and container (lxc) on the configured node.

    Raises:
        RuntimeError: if the node is unreachable or rejects the request.
    """
    guests: list[ProxmoxGuest] = []
    for guest_type, path in (("qemu", "qemu"), ("lxc", "lxc")):
        items = _pve_get(cfg, f"/nodes/{cfg.node}/{path}")
        guests.extend(ProxmoxGuest.from_api(guest_type, item) for item in items)
    return guests
