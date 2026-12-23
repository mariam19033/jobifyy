from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("jobs/", views.job_list, name="jobs"),
    path("jobs/<str:job_id>/", views.job_detail, name="job_detail"),
    path("register/", views.register, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile, name="profile"),
    path("apply/<str:job_id>/", views.apply_job, name="apply_job"),
    path("my-applications/", views.my_applications, name="my_applications"),
    path("cv/user/<str:user_id>/", views.view_user_cv, name="user_cv"),
    path("cv/application/<str:application_id>/", views.view_application_cv, name="application_cv"),
    path("admin-panel/", views.admin_dashboard, name="admin_dashboard"),
    path("admin-panel/add-job/", views.add_job, name="add_job"),
    path("admin-panel/job/<str:job_id>/delete/", views.delete_job, name="delete_job"),
    path("admin-panel/application/<str:application_id>/<str:status>/", views.update_application, name="update_application"),
]
