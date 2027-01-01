"""Configuration loading for Azure-Inspect.

Credentials are read from environment variables (typically via a local .env
file that is NEVER committed to the repository). See .env.example.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

_logger = logging.getLogger(__name__)

# Azure Resource Manager REST API version used across calls.
ARM_API_VERSION = "2024-03-01"

# Activity Log lives at tenant scope (providers/Microsoft.Insights/eventLogs)
# with the subscription pinned via an OData resourceId filter. Subscription-
# scoped eventLogs returns InvalidResourceType. 2017-03-01-preview is the
# version that reaches the API (a 403 then means the SPN lacks tenant Reader).
ACTIVITY_LOG_API_VERSION = "2017-03-01-preview"

# Where load_config looks for the .env file when not already in the environment.
DEFAULT_ENV_PATH = Path.cwd() / ".env"


@dataclass(frozen=True)
class AzureConfig:
    """Connection details for a service principal (client-credentials auth)."""

    tenant_id: str
    client_id: str
    client_secret: str
    subscription_id: str

    @property
    def authority(self) -> str:
        """MSAL authority endpoint for this tenant."""
        return f"https://login.microsoftonline.com/{self.tenant_id}"

    @property
    def arm_scope(self) -> list[str]:
        """Resource scope requested from MSAL for ARM access."""
        return ["https://management.azure.com/.default"]


_REQUIRED = ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET", "AZURE_SUBSCRIPTION_ID")


def load_config(env_path: Path | None = None) -> AzureConfig:
    """Load configuration from the environment, optionally loading a .env file first.

    Raises:
        RuntimeError: if any required environment variable is missing.
    """
    load_dotenv(env_path or DEFAULT_ENV_PATH)

    missing = [name for name in _REQUIRED if not os.getenv(name)]
    if missing:
        raise RuntimeError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )

    return AzureConfig(
        tenant_id=os.environ["AZURE_TENANT_ID"],
        client_id=os.environ["AZURE_CLIENT_ID"],
        client_secret=os.environ["AZURE_CLIENT_SECRET"],
        subscription_id=os.environ["AZURE_SUBSCRIPTION_ID"],
    )


@dataclass(frozen=True)
class ProxmoxConfig:
    """Connection details for a Proxmox VE node (API token auth)."""

    host: str
    node: str
    token_id: str
    token_secret: str
    port: int = 8006
    verify_ssl: bool = False

    @property
    def base_url(self) -> str:
        return f"https://{self.host}:{self.port}/api2/json"

    @property
    def auth_header(self) -> dict[str, str]:
        return {"Authorization": f"PVEAPIToken={self.token_id}={self.token_secret}"}


_PROXMOX_REQUIRED = ("PROXMOX_HOST", "PROXMOX_NODE", "PROXMOX_TOKEN_ID", "PROXMOX_TOKEN_SECRET")

_warned_insecure_proxmox = False


def load_proxmox_config(env_path: Path | None = None) -> ProxmoxConfig | None:
    """Load optional Proxmox node config from the environment.

    Unlike ``load_config``, this never raises: Proxmox monitoring is an
    optional add-on, so a missing/partial configuration just means the
    feature is disabled (returns ``None``) rather than a hard error.
    """
    global _warned_insecure_proxmox
    load_dotenv(env_path or DEFAULT_ENV_PATH)

    if any(not os.getenv(name) for name in _PROXMOX_REQUIRED):
        return None

    verify_ssl = os.getenv("PROXMOX_VERIFY_SSL", "0") == "1"
    if not verify_ssl and not _warned_insecure_proxmox:
        _warned_insecure_proxmox = True
        _logger.warning(
            "PROXMOX_VERIFY_SSL is not set; TLS certificate verification is "
            "disabled for the Proxmox API (fine for a self-signed cert on a "
            "trusted LAN, but vulnerable to MITM on any less-trusted "
            "network). Set PROXMOX_VERIFY_SSL=1 once a real certificate is "
            "in place."
        )

    return ProxmoxConfig(
        host=os.environ["PROXMOX_HOST"],
        node=os.environ["PROXMOX_NODE"],
        token_id=os.environ["PROXMOX_TOKEN_ID"],
        token_secret=os.environ["PROXMOX_TOKEN_SECRET"],
        port=int(os.getenv("PROXMOX_PORT", "8006")),
        verify_ssl=verify_ssl,
    )
