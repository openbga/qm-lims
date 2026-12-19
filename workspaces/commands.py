"""Run jobs against exactly one lab, using its normal roles and URL generation."""

from django.core.management.base import BaseCommand, CommandError
from django.urls import get_urlconf, set_urlconf

from .middleware import lab_urls
from .models import Laboratory
from .schemas import workspace


class LaboratoryCommand(BaseCommand):
    def create_parser(self, *args, **kwargs):
        parser = super().create_parser(*args, **kwargs)
        parser.add_argument("--lab", help="Laboratory code, required once labs are registered.")
        return parser

    def execute(self, *args, **options):
        code = options.pop("lab", None)
        if not code:
            if Laboratory.objects.exists():
                raise CommandError("Specify the laboratory code with --lab.")
            return super().execute(*args, **options)
        lab = Laboratory.objects.select_related("site").filter(code=code, ready=True).first()
        if not lab:
            raise CommandError("Unknown or unavailable laboratory.")
        if lab.primary:
            return super().execute(*args, **options)
        previous = get_urlconf()
        try:
            set_urlconf(lab_urls(code))
            with workspace(lab):
                return super().execute(*args, **options)
        finally:
            set_urlconf(previous)
