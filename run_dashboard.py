"""Launch the Azure-Inspect Flask dashboard, bound for LAN access."""
import os

from dotenv import load_dotenv

load_dotenv(".env")  # real Azure credentials

from azure_inspect.ui.app import create_app
from azure_inspect.cache import DataCache
from azure_inspect.refresher import start_refresher

cache = DataCache()
# Warm the cache in the background so the dashboard is instant and resilient.
start_refresher(cache, interval_min=int(os.getenv("REFRESH_INTERVAL_MIN", "15")))

app = create_app()

# Bind to all interfaces so it's reachable from the LAN — but only once a
# DASHBOARD_PASSWORD is set. Without one, the dashboard would otherwise be a
# fully open window into Azure inventory/cost/RBAC and Proxmox data for
# anyone on the same network segment, so fall back to localhost-only until
# either a password is set or the operator explicitly opts in.
password_set = bool(os.environ.get("DASHBOARD_PASSWORD"))
allow_open = os.environ.get("DASHBOARD_ALLOW_OPEN") == "1"
if password_set or allow_open:
    host = "0.0.0.0"
else:
    host = "127.0.0.1"
    app.logger.warning(
        "DASHBOARD_PASSWORD is not set; binding to 127.0.0.1 only (not the "
        "LAN). Set DASHBOARD_PASSWORD to make it reachable from other "
        "devices, or DASHBOARD_ALLOW_OPEN=1 to force LAN binding without a "
        "password (not recommended)."
    )
app.run(host=host, port=5010, debug=False)
