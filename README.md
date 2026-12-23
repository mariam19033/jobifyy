# Jobify — Django + Supabase Job Portal

## Features
- Public landing page and searchable job listings
- Candidate registration/login
- Candidate profile, education, skills and PDF CV upload
- Apply to jobs and track application status
- Admin dashboard, job publishing/archiving and application review
- Designed HTML emails: welcome email on registration, confirmation email on job application and status update emails
- Supabase Postgres tables: `users`, `jobs`, `applications`, `cv_files` (CV PDF bytes, readable only by the owner or an admin)

## Architecture
- Django handles routing, templates, sessions and forms.
- All application and account records are stored in Supabase Postgres (Django ORM).
- CV PDF files are stored in the Supabase Postgres table `cv_files` by default. This needs only `DATABASE_URL`, and the table is created automatically on the first upload.
- If `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` are set, CV files go to the private Supabase Storage bucket `cvs` instead, with signed links that last 1 hour.
- Django sessions use signed cookies.

## Setup (Windows)
1. Install Python 3.11+ and open the folder in VS Code.
2. Create and activate a virtual environment:
   ```powershell
   py -m venv venv
   .\venv\Scripts\activate
   ```
3. Install packages:
   ```powershell
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and set:
   - `DATABASE_URL` — Supabase Postgres connection string (use the pooler URL on Vercel).
   - `SECRET_KEY` — a unique secret string.
   - For real email delivery, set `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` (Gmail App Password) and `DEFAULT_FROM_EMAIL`.
     If `EMAIL_HOST_USER` is empty, emails are printed in the runserver console instead of being sent.
5. Create an admin account from the project folder:
   ```powershell
   py create_admin.py
   ```
6. Run:
   ```powershell
   py manage.py runserver
   ```
7. Open http://127.0.0.1:8000/

## Deploy on Vercel
Add these Environment Variables in the Vercel project settings:
- `DATABASE_URL` (Supabase pooler connection string, with SSL)
- `SECRET_KEY`
- `DEBUG` = `False`
- (Optional) `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` only if you want CVs in Supabase Storage instead of the `cv_files` table.

Then push the code. Vercel redeploys automatically.

## Move old local CVs to the database
If the database has CV paths and the PDF files are still in `media/cvs/` on your computer, run once:
```powershell
py migrate_cvs_to_db.py
```
This copies every old CV into the `cv_files` table. The stored paths do not change. (If you use Supabase Storage instead, run `py upload_cvs_to_supabase.py`.)

## Admin account
Use `/login/` with the admin email/password you created. Then open `/admin-panel/`.

## Notes
- `migrate_mongo_to_supabase.py` moves old MongoDB records into Supabase Postgres. It is only for the one-time migration.
- `portal/db.py` and `pymongo` are only used by that migration script.
