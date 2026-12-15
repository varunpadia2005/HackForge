import json
from pathlib import Path

from apps.api.app.main import app

output = Path(__file__).resolve().parents[3] / "packages" / "shared-schemas" / "openapi.json"
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(
    json.dumps(app.openapi(), sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8"
)
