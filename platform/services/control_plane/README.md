# control_plane

Owns all settings: teams, people, keys, models, routes. So far it has its tables, and a frame that starts, says that it is healthy and reports metrics.

## Files, in reading order

| File | Job |
|---|---|
| `src/control_plane/__main__.py` | Reads the settings and starts both apps |
| `src/control_plane/apps.py` | The public app and the internal one |
| `src/control_plane/settings.py` | What can be chosen at the start |
| [`src/control_plane/database/`](src/control_plane/database/README.md) | The tables, the rules that keep teams apart, and the database users |

The code grows in layers, `api` → `services` → `domain`, as the [architecture](../../../docs/architecture-v1.md#python-and-console-structure) describes.

## Two ports

| Port | For | Addresses |
|---|---|---|
| 8000 | The console | `/health` |
| 8001 | Our own services and monitoring. **Never published** ([why](../../../docs/decisions/0028-test-hooks-v1.md)) | `/health`, `/ready`, `/metrics` |

`/health` says that the process runs. `/ready` says that it can do its work: it reaches the database, logs in and finds the tables.

## Settings

| Variable | Default |
|---|---|
| `CONTROL_PLANE_HOST` | `127.0.0.1`, which only this computer can reach |
| `CONTROL_PLANE_PORT`, `CONTROL_PLANE_INTERNAL_PORT` | `8000`, `8001` |
| `CONTROL_PLANE_LOG_LEVEL` | `INFO` |
| `CONTROL_PLANE_DATABASE_HOST`, `_PORT`, `_NAME` | The database of `compose.yaml`: `127.0.0.1`, `5433`, `tomato` |
| `CONTROL_APP_DB_PASSWORD` | None. It must be set |
