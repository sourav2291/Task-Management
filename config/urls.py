from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from employees.forms import LoginForm

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            authentication_form=LoginForm, redirect_authenticated_user=True
        ),
        name="login",
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("api/integration/", include("integrations.urls")),
    path("api/", include("tasks.api_urls")),
    path("", include("employees.urls")),
    path("", include("tasks.urls")),
]
