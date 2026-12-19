import logging

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    SECRET_KEY="not-secret",
    ALLOWED_HOSTS=["testserver", "localhost"],
    DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    },
    INSTALLED_APPS=[
        "django.contrib.admin",
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "django.contrib.sessions",
        "django.contrib.messages",
    ],
    MIDDLEWARE=[
        "django.contrib.sessions.middleware.SessionMiddleware",
        "django.middleware.common.CommonMiddleware",
        "django.middleware.csrf.CsrfViewMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "django.contrib.messages.middleware.MessageMiddleware",
    ],
    TEMPLATES=[
        {
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "APP_DIRS": True,
            "OPTIONS": {
                "context_processors": [
                    "django.template.context_processors.request",
                    "django.contrib.auth.context_processors.auth",
                    "django.contrib.messages.context_processors.messages",
                ]
            },
        }
    ],
    ROOT_URLCONF=__name__,
    USE_TZ=True,
    DEFAULT_AUTO_FIELD="django.db.models.AutoField",
)

django.setup()

from django.contrib import admin  # noqa: E402
from django.contrib.auth.models import Group, Permission, User  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402
from django.test.utils import setup_test_environment  # noqa: E402
from django.urls import path, reverse  # noqa: E402

# The expected 403 of the second request is logged by django.request; keep the
# output of the script clean.
logging.disable(logging.CRITICAL)


class GroupAdmin(admin.ModelAdmin):
    save_as = True


site = admin.AdminSite(name="myadmin")
site.register(Group, GroupAdmin)

urlpatterns = [path("admin/", site.urls)]

call_command("migrate", verbosity=0, interactive=False)
setup_test_environment()

print("Django version:", django.get_version())

# A staff user that may change groups but may NOT add them.
user = User.objects.create_user("staff", password="secret", is_staff=True)
user.user_permissions.add(Permission.objects.get(codename="change_group"))
group = Group.objects.create(name="Editors")

client = Client()
client.force_login(user)

url = reverse("myadmin:auth_group_change", args=[group.pk])
response = client.get(url)
print("GET %s -> %s" % (url, response.status_code))

show_save_as_new = response.context["show_save_as_new"]
print("user.has_perm('auth.add_group') =", user.has_perm("auth.add_group"))
print("user.has_perm('auth.change_group') =", user.has_perm("auth.change_group"))
print("context['show_save_as_new'] =", show_save_as_new)
html = response.content.decode()
print('"Save as new" button rendered in HTML =', 'name="_saveasnew"' in html)

# What happens if the (wrongly displayed) button is submitted anyway?
post_response = client.post(url, {"_saveasnew": "", "name": "Copy of Editors"})
print("POST _saveasnew -> status", post_response.status_code)
print(
    "groups named 'Copy of Editors' after POST =",
    Group.objects.filter(name="Copy of Editors").count(),
)

if show_save_as_new:
    print("BUG: 'Save as new' is offered to a user without the add permission")
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
