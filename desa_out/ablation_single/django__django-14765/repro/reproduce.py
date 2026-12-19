"""Reproduce: ProjectState.__init__() should assert that real_apps is a set.

The issue asks that, since all internal callers now pass a set, __init__()
should assert that real_apps is a set when it is not None, instead of
silently converting any iterable to a set.
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    },
    INSTALLED_APPS=[
        "django.contrib.contenttypes",
        "django.contrib.auth",
    ],
    USE_TZ=True,
)
django.setup()

from django.db.migrations.state import ProjectState  # noqa: E402


# Sanity check: a set is accepted and stored as-is.
state = ProjectState(real_apps={"contenttypes"})
print("ProjectState(real_apps={'contenttypes'}).real_apps =", state.real_apps)

# The reported problem: a non-set (e.g. a list) is silently accepted and
# converted, instead of triggering the assertion the issue asks for.
try:
    state = ProjectState(real_apps=["contenttypes"])
except AssertionError as exc:
    print("AssertionError raised for a non-set real_apps:", exc)
    print("BUG_NOT_REPRODUCED")
else:
    print(
        "ProjectState(real_apps=['contenttypes']) was accepted without an "
        "assertion; real_apps became %r (type %s)"
        % (state.real_apps, type(state.real_apps).__name__)
    )
    print("BUG_REPRODUCED")
