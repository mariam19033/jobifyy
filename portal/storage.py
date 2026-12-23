import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.db import connection
from django.utils.text import get_valid_filename

logger = logging.getLogger(__name__)

BUCKET = "cvs"
CV_FOLDER = "cvs"
SIGNED_URL_SECONDS = 3600
PDF_TYPE = "application/pdf"

_table_ready = False


def supabase_enabled():
    return bool(settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY)


def ensure_cv_table():
    """Create the cv_files table in Postgres when it does not exist yet."""
    global _table_ready
    if _table_ready:
        return
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS cv_files (
                path varchar(500) PRIMARY KEY,
                data bytea NOT NULL,
                content_type varchar(100) NOT NULL DEFAULT 'application/pdf',
                updated_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )
    _table_ready = True


def save_cv_to_db(cv_path, data, content_type=PDF_TYPE):
    ensure_cv_table()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO cv_files (path, data, content_type, updated_at)
            VALUES (%s, %s, %s, now())
            ON CONFLICT (path) DO UPDATE
            SET data = EXCLUDED.data,
                content_type = EXCLUDED.content_type,
                updated_at = now()
            """,
            [cv_path, data, content_type],
        )


def load_cv(cv_path):
    """Return (bytes, content_type) for a stored CV, or None when missing."""
    if not cv_path:
        return None
    try:
        ensure_cv_table()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT data, content_type FROM cv_files WHERE path = %s",
                [cv_path],
            )
            row = cursor.fetchone()
    except Exception:
        logger.exception("Could not read CV %s from the database", cv_path)
        row = None
    if row:
        data = bytes(row[0])
        return data, row[1] or PDF_TYPE
    # Local files under media/cvs are still used as a fallback for old files.
    local_file = settings.MEDIA_ROOT / cv_path
    if local_file.is_file():
        return local_file.read_bytes(), PDF_TYPE
    return None


def _headers(extra=None):
    key = settings.SUPABASE_SERVICE_KEY
    headers = {"apikey": key}
    # New Supabase keys (sb_secret_..., sb_publishable_...) are not JWTs.
    # They must go in the apikey header only.
    if not key.startswith(("sb_secret_", "sb_publishable_")):
        headers["Authorization"] = f"Bearer {key}"
    if extra:
        headers.update(extra)
    return headers


def _request(method, path, data=None, headers=None, timeout=30):
    request = urllib.request.Request(
        f"{settings.SUPABASE_URL}/storage/v1{path}",
        data=data,
        method=method,
        headers=_headers(headers),
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def ensure_bucket():
    """Create the private CV bucket when it does not exist yet."""
    try:
        _request("GET", f"/bucket/{BUCKET}")
        return
    except urllib.error.HTTPError as exc:
        if exc.code not in (400, 404):
            raise
    payload = json.dumps(
        {
            "id": BUCKET,
            "name": BUCKET,
            "public": False,
            "file_size_limit": 5 * 1024 * 1024,
            "allowed_mime_types": [PDF_TYPE],
        }
    ).encode()
    try:
        _request("POST", "/bucket", data=payload, headers={"Content-Type": "application/json"})
    except urllib.error.HTTPError as exc:
        if exc.code != 409:
            raise


def upload_file(cv_path, data):
    """Upload PDF bytes to Supabase Storage at the given CV path."""
    ensure_bucket()
    _request(
        "POST",
        f"/object/{BUCKET}/{urllib.parse.quote(cv_path, safe='/')}",
        data=data,
        headers={
            "Content-Type": PDF_TYPE,
            "x-upsert": "true",
            "Cache-Control": "3600",
        },
    )


def save_cv(user_id, cv_file):
    """Save an uploaded PDF CV. Returns the path stored on the user row."""
    filename = get_valid_filename(f"{user_id}_{cv_file.name}")
    cv_path = f"{CV_FOLDER}/{filename}"
    data = cv_file.read()
    if supabase_enabled():
        upload_file(cv_path, data)
    else:
        save_cv_to_db(cv_path, data)
    return cv_path


def cv_url(cv_path):
    """Return a short-lived link to a private CV in Supabase Storage."""
    if not cv_path or not supabase_enabled():
        return ""
    body = json.dumps({"expiresIn": SIGNED_URL_SECONDS}).encode()
    try:
        raw = _request(
            "POST",
            f"/object/sign/{BUCKET}/{urllib.parse.quote(cv_path, safe='/')}",
            data=body,
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        signed = json.loads(raw).get("signedURL", "")
    except Exception:
        logger.exception("Could not create a signed URL for CV %s", cv_path)
        return ""
    if not signed:
        return ""
    if signed.startswith("http"):
        return signed
    if signed.startswith("/storage/v1"):
        return f"{settings.SUPABASE_URL}{signed}"
    return f"{settings.SUPABASE_URL}/storage/v1{signed}"
