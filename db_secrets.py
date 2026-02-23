import json
import os
from pathlib import Path

_secrets_path = Path(__file__).parent / "db_secrets.json"

if _secrets_path.exists():
    with open(_secrets_path) as f:
        _secrets = json.load(f)
    postgres_user = _secrets["user"]
    postgres_password = _secrets["password"]
else:
    postgres_user = os.environ.get("EARNINGS_DB_USER", "earnings_user")
    postgres_password = os.environ.get("EARNINGS_DB_PASSWORD", "earnings_pass")
