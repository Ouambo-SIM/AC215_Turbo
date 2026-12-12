"""Read-only Supabase PostgREST pagination (no SDK required)."""
import json
import os
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from .config import CustomerConfig

def _get_credentials():
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_KEY") or os.environ.get("SUPABASE_SECRET_KEY")
    if not url.startswith("https://") or not key:
        raise RuntimeError("Set SUPABASE_URL=https://... and SUPABASE_KEY in your environment")
    return url, key

def fetch_records(config: CustomerConfig, requester=None) -> list[dict]:
    """Snapshot up to max_rows, sorted by unique order key; GET only, no mutation."""
    url, key = _get_credentials()
    source = config.source
    requester = requester or urlopen
    records = []
    offset = 0
    while offset < source.max_rows:
        page_size = min(source.batch_size, source.max_rows - offset)
        query = {"select": "*", "order": f"{source.order_column}.asc", "limit": page_size, "offset": offset}
        if source.customer_column:
            query[source.customer_column] = "eq." + str(source.customer_value)
        endpoint = f"{url}/rest/v1/{quote(source.table)}?{urlencode(query)}"
        request = Request(endpoint, headers={"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"})
        try:
            response = requester(request, timeout=30)
            try:
                batch = json.loads(response.read().decode("utf-8"))
            finally:
                response.close()
        except HTTPError as exc:
            raise RuntimeError(f"Supabase query failed with HTTP {exc.code}; check table and read permissions") from exc
        if not isinstance(batch, list):
            raise ValueError("Expected Supabase REST response to be a list")
        records.extend(batch)
        offset += len(batch)
        if len(batch) < page_size:
            break
    ids = [r.get(source.order_column) for r in records]
    if None in ids or len(ids) != len(set(ids)):
        raise ValueError("order_column must be populated and unique for safe pagination")
    return records
