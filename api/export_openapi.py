"""Write the API contract to api/openapi.json (source for web/src/api/schema.d.ts, D7)."""
import json
from pathlib import Path

from cinescout_api.app import create_app

spec = create_app(runner=lambda f, p: None, preload_model=False).openapi()
out = Path(__file__).with_name("openapi.json")
out.write_text(json.dumps(spec, indent=1), newline="\n")   # the same file on every system
print("wrote", out)
