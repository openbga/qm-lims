"""One organization. Only directory data and explicit grants span workspaces."""

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.validators import RegexValidator
from django.db import models

code_validator = RegexValidator(
    r"^[a-z][a-z0-9-]*\Z",
    "Use a lowercase letter first, then lowercase letters, digits or hyphens.",
)


class Site(models.Model):
    code = models.CharField(max_length=24, unique=True, validators=[code_validator])
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Laboratory(models.Model):
    site = models.ForeignKey(Site, on_delete=models.PROTECT)
    code = models.CharField(max_length=24, unique=True, validators=[code_validator])
    name = models.CharField(max_length=100)
    primary = models.BooleanField(default=False)
    ready = models.BooleanField(default=False)

    class Meta:
        ordering = ["site__name", "name", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["primary"], condition=models.Q(primary=True), name="one_primary_lab"
            ),
            models.UniqueConstraint(fields=["site", "name"], name="unique_site_lab"),
        ]

    def __str__(self):
        return f"{self.site.name} · {self.name} ({self.code})"

    @property
    def schema(self):
        return "public" if self.primary else f"oq_lab_{int(self.pk)}"

    @property
    def url(self):
        return "/" if self.primary else f"/labs/{self.code}/"

    def identity(self):
        return {
            "site": self.site.code,
            "site_name": self.site.name,
            "lab": self.code,
            "lab_name": self.name,
        }


class Assignment(models.Model):
    """The primary lab retains Django's original user/groups through table."""

    lab = models.ForeignKey(Laboratory, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    group = models.ForeignKey(Group, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lab", "user", "group"], name="unique_lab_role")
        ]


class Client(models.Model):
    code = models.SlugField(max_length=48, unique=True)
    name = models.CharField(max_length=160)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} · {self.name}"

    def identity(self):
        return {"code": self.code, "name": self.name}
