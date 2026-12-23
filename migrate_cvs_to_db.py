"""Move CV files from local media/cvs into the Postgres cv_files table.

Run this once in the project folder:

    venv\\Scripts\\python migrate_cvs_to_db.py

CV paths in the database stay the same, so old CV links keep working.
"""

import os
import sys

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "jobify.settings")
django.setup()

from django.conf import settings  # noqa: E402

from portal.models import Application, User  # noqa: E402
from portal.storage import load_cv, save_cv_to_db  # noqa: E402


def main():
    paths = set(User.objects.exclude(cv="").values_list("cv", flat=True))
    paths.update(Application.objects.exclude(cv="").values_list("cv", flat=True))
    if not paths:
        print("No CV records found in the database.")
        return 0
    moved = 0
    missing = 0
    for cv_path in sorted(paths):
        local_file = settings.MEDIA_ROOT / cv_path
        if not local_file.is_file():
            if load_cv(cv_path):
                print("Already in database:", cv_path)
            else:
                print("Local file not found, skipped:", cv_path)
                missing += 1
            continue
        save_cv_to_db(cv_path, local_file.read_bytes())
        print("Moved to database:", cv_path)
        moved += 1
    print(f"Done. Moved: {moved}, skipped: {missing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
