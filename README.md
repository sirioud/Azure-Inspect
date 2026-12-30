# Azure-Inspect

A small tool to inspect an Azure subscription's **resources**, **cost**, and
**activity log** using a service principal (client-credentials auth). It ships
both a CLI and a Flask dashboard.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env   # then fill in your real service-principal credentials
```

Required environment variables (see `.env.example`):

| Variable | Purpose |
| --- | --- |
| `AZURE_TENANT_ID` | Entra ID tenant |
| `AZURE_CLIENT_ID` | Service-principal app id |
| `AZURE_CLIENT_SECRET` | Service-principal secret |
| `AZURE_SUBSCRIPTION_ID` | Target subscription |
| `DASHBOARD_PASSWORD` | *Optional.* If set, the dashboard requires this password to sign in (session cookie). Leave unset for an open dashboard. |
| `DASHBOARD_SECRET` | *Optional.* Secret used to sign the session cookie. Generate a random value; if unset a new one is generated each start (logins expire on restart). |
| `DASHBOARD_SECURE_COOKIE` | *Optional.* Set to `1` to mark the session cookie `Secure` (required when serving over HTTPS). Leave `0` on plain HTTP / LAN. |

> ⚠️ Never commit your real `.env`. It is git-ignored.

### Optional: local Proxmox node monitoring

Set `PROXMOX_HOST`, `PROXMOX_NODE`, `PROXMOX_TOKEN_ID` and
`PROXMOX_TOKEN_SECRET` (see `.env.example`) to add a "Local node (Proxmox)"
section to the dashboard — node CPU/memory/disk/uptime plus every VM/CT's
status. Leave them unset and that section just shows a "not configured"
state; nothing else is affected.

Create a dedicated **read-only** API token on the Proxmox node itself:

```bash
pveum user token add root@pam azure-inspect --privsep 1
pveum acl modify / --tokens 'root@pam!azure-inspect' --roles PVEAuditor
```

`PVEAuditor` can only read status — it cannot start/stop/modify anything.

## CLI

```bash
azure-inspect resources                 # list resource groups
azure-inspect cost --days 30            # cost per resource group (trailing 30d)
azure-inspect activity --hours 24       # recent activity-log events
```

Or run as a module: `python -m azure_inspect ...`

## Dashboard

```bash
python -m azure_inspect.ui
# open http://127.0.0.1:5000
```

If `DASHBOARD_PASSWORD` is set, visitors are redirected to a login page and must
enter it before the dashboard (or its `/api/*` endpoints) is reachable. Log out
via the **Logout** link in the header. The service-principal Azure credentials in
`.env` are separate from the dashboard password — the password only gates the
web UI, it does not change how Azure is queried.

> 🔒 When exposing the dashboard beyond a trusted network, set
> `DASHBOARD_SECURE_COOKIE=1` behind TLS and use a strong `DASHBOARD_PASSWORD`.


## Architecture

- `config` — loads credentials into a frozen `AzureConfig` dataclass
- `auth` — MSAL client-credentials token acquisition
- `models` — `ResourceGroup`, `CostSummary`, `ActivityEvent` dataclasses
- `resources` — ARM resource-group listing
- `costs` — Cost Management per-RG aggregation
- `logs` — Monitor activity-log fetch
- `cli` — argparse entry point
- `ui` — Flask dashboard
- `proxmox` — optional local Proxmox node status + VM/CT listing
- `alerts` — best-effort Telegram alerts + local alert history for the dashboard

## Notes on permissions

The service principal needs at least **Reader** on the subscription and access
to the **Microsoft.CostManagement** data (Cost Management Reader role). The
optional Proxmox token needs only the built-in **PVEAuditor** role.

## Alerts

A background refresher (`refresher.py`) periodically checks for:

- an Azure spend spike vs. the 7-day median,
- a new Azure resource group,
- stale cost data (refresh failing repeatedly),
- an Azure RBAC role assignment added or removed (**permission changes**),
- (if Proxmox is configured) the Proxmox node going unreachable, and
- (if Proxmox is configured) a previously-running VM/CT stopping (**critical service down**).

Each alert type is cooldown-gated (12h by default) so a sustained condition
alerts once, not every refresh cycle. Alerts post to Telegram when
`~/.hermes/.env` has `TELEGRAM_BOT_TOKEN`/`TELEGRAM_HOME_CHANNEL` configured,
and are always recorded to local history, visible on the dashboard's "Recent
alerts" section regardless of whether Telegram delivery succeeded.
