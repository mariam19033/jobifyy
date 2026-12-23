"""Upload CV files from local media/cvs to Supabase Storage.

Run this once after you set SUPABASE_URL and SUPABASE_SERVICE_KEY in .env:

    py upload_cvs_to_supabase.py

CV paths in the database stay the same, so old CV links keep working.
"""

import os
import sys

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "jobify.settings")
django.setup()

from django.conf import settings  # noqa: E402

from portal.models import Application, User  # noqa: E402
from portal.storage import ensure_bucket, supabase_enabled, upload_file  # noqa: E402


def main():
    if not supabase_enabled():
        print("Set SUPABASE_URL and SUPABASE_SERVICE_KEY in .env first.")
        return 1
    paths = set(User.objects.exclude(cv="").values_list("cv", flat=True))
    paths.update(Application.objects.exclude(cv="").values_list("cv", flat=True))
    if not paths:
        print("No CV records found in the database.")
        return 0
    ensure_bucket()
    uploaded = 0
    missing = 0
    for cv_path in sorted(paths):
        local_file = settings.MEDIA_ROOT / cv_path
        if not local_file.is_file():
            print("Local file not found, skipped:", cv_path)
            missing += 1
            continue
        upload_file(cv_path, local_file.read_bytes())
        print("Uploaded:", cv_path)
        uploaded += 1
    print(f"Done. Uploaded: {uploaded}, skipped: {missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
