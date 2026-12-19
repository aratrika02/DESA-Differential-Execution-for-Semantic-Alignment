from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db.migrations.state import ProjectState

def labels(value):
    return sorted(ProjectState(real_apps=value).real_apps)

case('empty_list', lambda: labels([]))
case('empty_tuple', lambda: labels(()))
case('empty_frozenset', lambda: labels(frozenset()))
