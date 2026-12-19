"""The URL binds the lab, including in old tabs and submitted forms."""

from functools import lru_cache
from itertools import islice

from django.contrib.auth.views import redirect_to_login
from django.http import FileResponse, HttpResponseNotFound
from django.urls import get_urlconf, include, path, set_urlconf

from .access import LAB_ROLES
from .models import Laboratory
from .schemas import workspace


class LabURLs:
    handler403 = "accounts.views.permission_denied"

    def __init__(self, code):
        from config.urls import common_patterns, laboratory_patterns

        self.urlpatterns = [*common_patterns, path(f"labs/{code}/", include(laboratory_patterns))]


@lru_cache(maxsize=128)
def lab_urls(code):
    return LabURLs(code)


def available_labs(user):
    return Laboratory.objects.filter(
        primary=False,
        ready=True,
        assignment__user=user,
        assignment__user__is_active=True,
        assignment__user__session_epoch=user.session_epoch,
        assignment__group__name__in=LAB_ROLES,
    )


def stream_in_lab(content, lab, urlconf, user):
    """CSV rows can query the database long after the view returns.

    Read a bounded batch in the lab. Release both contexts before yielding to
    the server, including when the caller stops partway through the response.
    """
    rows = iter(content)
    while available_labs(user).filter(pk=lab.pk).exists():
        previous = get_urlconf()
        try:
            set_urlconf(urlconf)
            with workspace(lab):
                batch = list(islice(rows, 128))
        finally:
            set_urlconf(previous)
        yield from batch
        if len(batch) < 128:
            return


class LaboratoryMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith("/labs/"):
            return self.get_response(request)
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        code = request.path_info.split("/", 3)[2]
        lab = available_labs(request.user).filter(code=code).select_related("site").first()
        if not lab:
            return HttpResponseNotFound("Laboratory unavailable.")
        previous = get_urlconf()
        request.urlconf = lab_urls(lab.code)
        request.laboratory = lab
        try:
            with workspace(lab):
                response = self.get_response(request)
                # FileResponse sends a completed artifact and never queries the ORM.
                if response.streaming and not isinstance(response, FileResponse):
                    response.streaming_content = stream_in_lab(
                        response.streaming_content, lab, request.urlconf, request.user
                    )
                return response
        finally:
            set_urlconf(previous)
