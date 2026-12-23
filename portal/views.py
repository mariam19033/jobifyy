import logging
from datetime import datetime, timezone
from uuid import uuid4

from urllib.parse import quote

from django.contrib import messages
from django.db import IntegrityError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .emails import send_application_email, send_status_email, send_welcome_email
from .models import Application, Job, User
from .security import hash_password, verify_password
from .storage import cv_url, load_cv, save_cv, supabase_enabled

logger = logging.getLogger(__name__)


def new_id():
    return uuid4().hex[:24]


def current_user(request):
    uid = request.session.get("user_id")
    if not uid:
        return None
    return User.objects.filter(id=uid).first()


def application_email_data(application):
    return {
        "job_id": application.job_id,
        "job_title": application.job_title,
        "company": application.company,
        "job_type": application.job_type,
        "salary": application.salary,
        "location": application.location,
        "candidate_name": application.candidate_name,
        "candidate_email": application.candidate_email,
        "status": application.status,
    }


def home(request):
    featured = list(Job.objects.filter(active=True).order_by("-created_at")[:6])
    return render(request, "home.html", {"jobs": featured, "user": current_user(request)})


def job_list(request):
    q = request.GET.get("q", "").strip()
    results = Job.objects.filter(active=True)
    if q:
        results = results.filter(
            Q(title__icontains=q) | Q(company__icontains=q) | Q(location__icontains=q)
        )
    return render(
        request,
        "jobs.html",
        {"jobs": list(results.order_by("-created_at")), "q": q, "user": current_user(request)},
    )


def job_detail(request, job_id):
    job = Job.objects.filter(id=job_id, active=True).first()
    if not job:
        messages.error(request, "That job could not be found.")
        return redirect("jobs")
    user = current_user(request)
    already_applied = bool(
        user and Application.objects.filter(job_id=job_id, candidate_id=user.id).exists()
    )
    return render(
        request,
        "job_detail.html",
        {"job": job, "user": user, "already_applied": already_applied},
    )


def register(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        if not name or not email or len(password) < 8:
            messages.error(request, "Enter your name, email and a password of at least 8 characters.")
        elif User.objects.filter(email=email).exists():
            messages.error(request, "An account with this email already exists.")
        else:
            user = User.objects.create(
                id=new_id(),
                name=name,
                email=email,
                password_hash=hash_password(password),
                role="candidate",
                created_at=datetime.now(timezone.utc),
            )
            request.session["user_id"] = user.id
            send_welcome_email(name, email, request.build_absolute_uri("/").rstrip("/"))
            return redirect("profile")
    return render(request, "register.html", {"user": current_user(request)})


def login_view(request):
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        user = User.objects.filter(email=email).first()
        if user and verify_password(password, user.password_hash):
            request.session["user_id"] = user.id
            return redirect("admin_dashboard" if user.role == "admin" else "home")
        messages.error(request, "Invalid email or password.")
    return render(request, "login.html", {"user": current_user(request)})


def logout_view(request):
    request.session.flush()
    return redirect("home")


def profile(request):
    user = current_user(request)
    if not user:
        return redirect("login")
    if request.method == "POST":
        user.name = request.POST.get("name", "").strip()
        user.phone = request.POST.get("phone", "").strip()
        user.education = request.POST.get("education", "").strip()
        user.skills = request.POST.get("skills", "").strip()
        cv = request.FILES.get("cv")
        if cv:
            if cv.size > 5 * 1024 * 1024 or not cv.name.lower().endswith(".pdf"):
                messages.error(request, "CV must be a PDF file smaller than 5 MB.")
                return render(request, "profile.html", {"user": user})
            try:
                user.cv = save_cv(user.id, cv)
            except Exception:
                logger.exception("CV upload failed for user %s", user.id)
                messages.error(request, "CV upload failed. Please try again.")
                return render(request, "profile.html", {"user": user})
        user.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("profile")
    return render(request, "profile.html", {"user": user})


def apply_job(request, job_id):
    user = current_user(request)
    if not user:
        return redirect("login")
    if user.role != "candidate":
        messages.error(request, "Only candidates can apply for jobs.")
        return redirect("jobs")
    if not user.cv:
        messages.error(request, "Please upload your PDF CV in your profile before applying.")
        return redirect("profile")
    job = Job.objects.filter(id=job_id, active=True).first()
    if not job:
        messages.error(request, "Job is no longer available.")
        return redirect("jobs")
    if Application.objects.filter(job_id=job_id, candidate_id=user.id).exists():
        messages.warning(request, "You have already applied for this job.")
        return redirect("my_applications")
    application = Application(
        id=new_id(),
        job_id=job.id,
        job_title=job.title,
        company=job.company,
        job_type=job.job_type,
        salary=job.salary,
        location=job.location,
        candidate_id=user.id,
        candidate_name=user.name,
        candidate_email=user.email,
        cv=user.cv,
        status="Pending",
        created_at=datetime.now(timezone.utc),
    )
    try:
        application.save()
    except IntegrityError:
        messages.warning(request, "You have already applied for this job.")
        return redirect("my_applications")
    messages.success(request, "Application submitted successfully.")
    send_application_email(
        application_email_data(application), request.build_absolute_uri("/").rstrip("/")
    )
    return redirect("my_applications")


def my_applications(request):
    user = current_user(request)
    if not user:
        return redirect("login")
    rows = list(Application.objects.filter(candidate_id=user.id).order_by("-created_at"))
    return render(request, "my_applications.html", {"applications": rows, "user": user})


def _cv_response(request, cv_path, fallback):
    if supabase_enabled():
        link = cv_url(cv_path)
        if not link:
            messages.error(request, "CV file is not available right now.")
            return redirect(fallback)
        return redirect(link)
    stored = load_cv(cv_path)
    if not stored:
        messages.error(request, "CV file is not available right now.")
        return redirect(fallback)
    data, content_type = stored
    filename = cv_path.rsplit("/", 1)[-1]
    response = HttpResponse(data, content_type=content_type)
    response["Content-Disposition"] = f"inline; filename=\"{quote(filename)}\""
    return response


def view_user_cv(request, user_id):
    user = current_user(request)
    if not user:
        return redirect("login")
    if user.id != user_id and user.role != "admin":
        messages.error(request, "You cannot view this CV.")
        return redirect("home")
    owner = User.objects.filter(id=user_id).first()
    if not owner or not owner.cv:
        messages.error(request, "No CV uploaded.")
        return redirect("profile")
    return _cv_response(request, owner.cv, "profile")


def view_application_cv(request, application_id):
    user = current_user(request)
    if not user:
        return redirect("login")
    application = Application.objects.filter(id=application_id).first()
    if not application or not application.cv:
        messages.error(request, "No CV found for this application.")
        return redirect("home")
    if user.role != "admin" and application.candidate_id != user.id:
        messages.error(request, "You cannot view this CV.")
        return redirect("home")
    return _cv_response(request, application.cv, "my_applications")


def admin_required(request):
    user = current_user(request)
    return user if user and user.role == "admin" else None


def admin_dashboard(request):
    user = admin_required(request)
    if not user:
        messages.error(request, "Please sign in with an admin account.")
        return redirect("login")
    all_jobs = list(Job.objects.all().order_by("-created_at"))
    apps = list(Application.objects.all().order_by("-created_at"))
    return render(
        request,
        "admin_dashboard.html",
        {
            "user": user,
            "jobs": all_jobs,
            "applications": apps,
            "candidate_count": User.objects.filter(role="candidate").count(),
            "application_count": Application.objects.count(),
        },
    )


def add_job(request):
    user = admin_required(request)
    if not user:
        return redirect("login")
    if request.method == "POST":
        required = ["title", "company", "location", "job_type", "salary", "description", "requirements"]
        data = {key: request.POST.get(key, "").strip() for key in required}
        if not all(data.values()):
            messages.error(request, "Please complete all job fields.")
        else:
            Job.objects.create(
                id=new_id(), active=True, created_at=datetime.now(timezone.utc), **data
            )
            messages.success(request, "Job published.")
            return redirect("admin_dashboard")
    return render(request, "add_job.html", {"user": user})


@require_POST
def delete_job(request, job_id):
    if not admin_required(request):
        return redirect("login")
    updated = Job.objects.filter(id=job_id).update(active=False)
    if updated:
        messages.success(request, "Job removed from public listings.")
    else:
        messages.error(request, "Invalid job.")
    return redirect("admin_dashboard")


@require_POST
def update_application(request, application_id, status):
    if not admin_required(request):
        return redirect("login")
    allowed = ["Under Review", "Shortlisted", "Rejected", "Accepted"]
    if status not in allowed:
        messages.error(request, "Invalid status.")
    else:
        application = Application.objects.filter(id=application_id).first()
        if not application:
            messages.error(request, "Invalid application.")
        else:
            application.status = status
            application.save(update_fields=["status"])
            send_status_email(
                application_email_data(application),
                status,
                request.build_absolute_uri("/").rstrip("/"),
            )
            messages.success(request, "Application status updated.")
    return redirect("admin_dashboard")
