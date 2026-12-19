from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import include, path

from accounts.views import SignIn, login_passkey, login_sso, login_sso_callback, login_verify
from config import views
from reporting.views import public_check

handler403 = "accounts.views.permission_denied"

common_patterns = [
    path("health/", views.health, name="health"),
    path("ready/", views.ready, name="ready"),
    path("accounts/login/", SignIn.as_view(), name="login"),
    path("accounts/login/verify/", login_verify, name="login_verify"),
    path("accounts/login/passkey/", login_passkey, name="login_passkey"),
    path("accounts/login/sso/", login_sso, name="login_sso"),
    path("accounts/login/sso/callback/", login_sso_callback, name="login_sso_callback"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    # Without an account, and only where the deployment offers it (CERTIFICATE_CHECK).
    path("check/", public_check, name="certificate_check"),
    path("accounts/", include("accounts.urls")),
    path("admin/", admin.site.urls),
    path("", include("assistants.urls")),
]

laboratory_patterns = [
    path("page-docs/", include("pagedocs.urls")),
    path("whats-new/", include("whatsnew.urls")),
    path("", include("core.urls")),
    path("", include("quality.urls")),
    path("manufacturing/", include("manufacturing.urls")),
    path("testing/", include("analytical.urls")),
    path("worksheets/", include("worksheets.urls")),
    path("stability/", include("stability.urls")),
    path("sampling/", include("sampling.urls")),
    path("catalog/", include("catalog.urls")),
    path("suppliers/", include("suppliers.urls")),
    path("laboratory/", include("laboratory.urls")),
    path("validation/", include("validation.urls")),
    path("impact/", include("impact.urls")),
    path("planning/", include("planning.urls")),
    path("trends/", include("trending.urls")),
    path("monitoring/", include("monitoring.urls")),
    path("cleaning/", include("cleaning.urls")),
    path("", include("labels.urls")),
    path("", include("reporting.urls")),
]

urlpatterns = [*common_patterns, *laboratory_patterns]
