import json
from urllib.request import Request, urlopen


def post_rows(url: str, body: bytes, content_type: str) -> list[dict]:
    request = Request(url, body, {"Content-Type": content_type, "Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        rows = json.load(response)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("expected a list of annotation records")
    return rows
