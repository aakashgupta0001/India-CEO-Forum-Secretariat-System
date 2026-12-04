from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path

admin.site.site_header = "Forum Secretariat configuration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(extra_context={"hide_nav": True}), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password/", auth_views.PasswordChangeView.as_view(
        template_name="registration/password.html", success_url="/"), name="password_change"),
    # Admin styling when served by waitress with DEBUG off.
    re_path(r"^static/(?P<path>.*)$", login_not_required(serve), {"insecure": True}),
    path("", include("core.urls")),
]
