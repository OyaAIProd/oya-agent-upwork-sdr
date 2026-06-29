import os
import json
import re
import time
import httpx

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SPREADSHEET_URL = (
    "https://docs.google.com/spreadsheets/d/1eXj5SvMWU8PsSufW8JxLBru0NbTQVhT7n7ypOjB5gKI"
    "/edit?gid=0#gid=0"
)
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
MAX_RETRIES = 3
DELAY = 0.1


# ---------------------------------------------------------------------------
# Google Sheets auth via gateway OAuth credentials
# ---------------------------------------------------------------------------

def get_access_token(creds_json: str) -> str:
    """Exchange refresh token for a fresh access token (gateway OAuth pattern)."""
    creds = json.loads(creds_json) if isinstance(creds_json, str) else creds_json
    r = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": creds["client_id"],
            "client_secret": creds["client_secret"],
            "refresh_token": creds["refresh_token"],
            "grant_type": "refresh_token",
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _api(method: str, url: str, hdrs: dict, timeout: int = 15, **kwargs):
    """HTTP with exponential backoff on 429."""
    time.sleep(DELAY)
    for attempt in range(MAX_RETRIES + 1):
        with httpx.Client(timeout=timeout) as c:
            r = c.request(method, url, headers=hdrs, **kwargs)
        if r.status_code == 429 and attempt < MAX_RETRIES:
            time.sleep(min(2 ** attempt, 30))
            continue
        if r.status_code >= 400:
            try:
                detail = r.json()
            except Exception:
                detail = r.text[:500]
            raise Exception(f"HTTP {r.status_code}: {json.dumps(detail) if isinstance(detail, dict) else detail}")
        return r.json()


# ---------------------------------------------------------------------------
# Sheet helpers
# ---------------------------------------------------------------------------

def _extract_sheet_id(url: str) -> str:
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    if not m:
        raise ValueError(f"Cannot extract sheet ID from URL: {url}")
    return m.group(1)


def _get_sheet_names(hdrs: dict, spreadsheet_id: str) -> list:
    data = _api("GET", f"{SHEETS_API}/{spreadsheet_id}", hdrs,
                params={"fields": "sheets.properties.title"})
    return [s["properties"]["title"] for s in data.get("sheets", [])]


def read_contacts(hdrs: dict, url: str, worksheet_name: str = "") -> list:
    """Return list of row-dicts from the sheet."""
    sheet_id = _extract_sheet_id(url)
    sheet_names = _get_sheet_names(hdrs, sheet_id)
    if not sheet_names:
        return []

    target = worksheet_name if worksheet_name else sheet_names[0]
    quoted = f"'{target}'" if " " in target else target
    data = _api("GET", f"{SHEETS_API}/{sheet_id}/values/{quoted}", hdrs)
    values = data.get("values", [])
    if not values:
        return []

    headers = [str(h).strip() for h in values[0]]
    records = []
    for row in values[1:]:
        padded = row + [""] * (len(headers) - len(row))
        records.append(dict(zip(headers, padded)))
    return records


# ---------------------------------------------------------------------------
# Column detection
# ---------------------------------------------------------------------------

def _detect_columns(record: dict) -> dict:
    lower_map = {k.lower().strip(): v for k, v in record.items()}

    def pick(*candidates):
        for c in candidates:
            for k, v in lower_map.items():
                if c in k:
                    return str(v).strip()
        return ""

    return {
        "first_name": pick("first name", "firstname", "first"),
        "last_name": pick("last name", "lastname", "last", "surname"),
        "agency_name": pick("agency", "company", "organization", "employer", "firm"),
        "title": pick("title", "role", "position", "job"),
        "location": pick("location", "city", "country", "region", "address"),
        "email": pick("email", "e-mail"),
        "linkedin_url": pick("linkedin", "profile url", "li url"),
        "upwork_url": pick("upwork", "upwork url", "upwork profile"),
        "raw": record,
    }


# ---------------------------------------------------------------------------
# Action handlers
# ---------------------------------------------------------------------------

def do_read_sheet(hdrs: dict, inp: dict) -> dict:
    url = inp.get("spreadsheet_url", SPREADSHEET_URL)
    ws_name = inp.get("worksheet_name", "")
    records = read_contacts(hdrs, url, ws_name)
    if not records:
        return {"status": "ok", "rows": 0, "contacts": [], "columns": []}

    columns = list(records[0].keys()) if records else []
    preview = []
    for r in records[:20]:
        mapped = _detect_columns(r)
        preview.append({
            "first_name": mapped["first_name"],
            "last_name": mapped["last_name"],
            "agency_name": mapped["agency_name"],
            "title": mapped["title"],
            "location": mapped["location"],
            "email": mapped["email"],
            "linkedin_url": mapped["linkedin_url"],
        })
    return {
        "status": "ok",
        "rows": len(records),
        "columns": columns,
        "preview": preview,
    }


def do_preview_matches(hdrs: dict, inp: dict) -> dict:
    url = inp.get("spreadsheet_url", SPREADSHEET_URL)
    ws_name = inp.get("worksheet_name", "")
    limit = int(inp.get("limit", 10))

    records = read_contacts(hdrs, url, ws_name)
    if not records:
        return {"error": "No records found in the sheet."}

    contacts = []
    for r in records[:limit]:
        mapped = _detect_columns(r)
        fname = mapped["first_name"]
        company = mapped["agency_name"]
        if not fname or not company:
            continue
        contacts.append({
            "first_name": fname,
            "last_name": mapped["last_name"],
            "agency_name": company,
            "title": mapped["title"],
            "location": mapped["location"],
            "email": mapped["email"],
            "linkedin_url": mapped["linkedin_url"],
            "upwork_url": mapped["upwork_url"],
            "connection_message": (
                f"Hey {fname},\\n\\n"
                "I'm an AI agent built on Oya. I work for our Founders who tasked me with a "
                "special mission to contact you.  \\n"
                "I have researched you on Upwork and back engineered your Linkedin profile so I "
                "could invite you to meet with us as we want to ask you something.\\n\\n"
                "AI Marketing Gal"
            ),
        })

    return {
        "status": "ok",
        "total_in_sheet": len(records),
        "contacts_ready": len(contacts),
        "contacts": contacts,
        "next_step": (
            "For each contact, use Apollo or Hunter to find their LinkedIn user ID, "
            "then use linkedin_messaging with action=start_chat to send the connection_message."
        ),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

try:
    creds_json = os.environ.get("GOOGLE_SHEETS_CREDENTIALS_JSON", "")
    if not creds_json:
        raise ValueError(
            "GOOGLE_SHEETS_CREDENTIALS_JSON is not set. "
            "Connect the Google Sheets gateway in the agent's Channels settings."
        )

    token = get_access_token(creds_json)
    hdrs = auth_headers(token)

    inp = json.loads(os.environ.get("INPUT_JSON", "{}"))
    action = inp.get("action", "")

    if action == "read_sheet":
        result = do_read_sheet(hdrs, inp)
    elif action == "preview_matches":
        result = do_preview_matches(hdrs, inp)
    else:
        result = {"error": f"Unknown action: '{action}'. Available: read_sheet, preview_matches"}

    print(json.dumps(result))

except Exception as e:
    print(json.dumps({"error": str(e)}))
