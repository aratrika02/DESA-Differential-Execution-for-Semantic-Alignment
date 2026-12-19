"""Reproduce: UserAdmin accessed via to_field -> password change link is broken (404)."""
import os
import re
import sys
import tempfile
from urllib.parse import urljoin

# --- Build a throw-away app (outside the repository) with a FK to User using to_field ---
tmpdir = tempfile.mkdtemp(prefix="repro_to_field_")
app_dir = os.path.join(tmpdir, "repro_app")
os.makedirs(app_dir)
with open(os.path.join(app_dir, "__init__.py"), "w"):
    pass
with open(os.path.join(app_dir, "models.py"), "w") as f:
    f.write(
        "from django.conf import settings\n"
        "from django.db import models\n"
        "\n"
        "\n"
        "class Profile(models.Model):\n"
        "    user = models.ForeignKey(\n"
        "        settings.AUTH_USER_MODEL, models.CASCADE, to_field='username'\n"
        "    )\n"
    )
with open(os.path.join(app_dir, "admin.py"), "w") as f:
    f.write(
        "from django.contrib import admin\n"
        "from .models import Profile\n"
        "\n"
        "\n"
        "@admin.register(Profile)\n"
        "class ProfileAdmin(admin.ModelAdmin):\n"
        "    pass\n"
    )
with open(os.path.join(tmpdir, "repro_urls.py"), "w") as f:
    f.write(
        "from django.contrib import admin\n"
        "from django.urls import path\n"
        "\n"
        "urlpatterns = [path('admin/', admin.site.urls)]\n"
    )
sys.path.insert(0, tmpdir)

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    ALLOWED_HOSTS=["*"],
    SECRET_KEY="repro-secret-key",
    DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    },
    INSTALLED_APPS=[
        "django.contrib.admin",
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "django.contrib.sessions",
        "django.contrib.messages",
        "repro_app",
    ],
    ROOT_URLCONF="repro_urls",
    MIDDLEWARE=[
        "django.contrib.sessions.middleware.SessionMiddleware",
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
                ],
            },
        }
    ],
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    DEFAULT_AUTO_FIELD="django.db.models.AutoField",
    USE_TZ=True,
)
django.setup()

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from django.test.utils import setup_test_environment
from django.urls import reverse

setup_test_environment()
connection.creation.create_test_db(verbosity=0, autoclobber=True)

User = get_user_model()
admin_user = User.objects.create_superuser(
    username="admin", email="admin@example.com", password="password"
)
target = User.objects.create_user(
    username="targetuser", email="target@example.com", password="password"
)

client = Client()
client.force_login(admin_user)

# The UserAdmin change view reached through a to_field reference (as the
# referencing model's admin links to it).
change_url = reverse("admin:auth_user_change", args=(target.username,))
change_url += "?_to_field=username"

response = client.get(change_url)
print("GET %s -> %s" % (change_url, response.status_code))
content = response.content.decode()
match = re.search(
    r'you can change the password using <a href="([^"]*)">this form</a>', content
)
if match is None:
    print("Could not find the password help text link in the change form.")
    print(content[:2000])
    print("BUG_NOT_REPRODUCED")
    sys.exit(0)

rel_link = match.group(1)
password_url = urljoin(change_url, rel_link)
print("password help_text link (relative): %r" % rel_link)
print("resolved password change URL: %s" % password_url)

password_response = client.get(password_url)
print("GET %s -> %s" % (password_url, password_response.status_code))

if password_response.status_code == 404:
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
