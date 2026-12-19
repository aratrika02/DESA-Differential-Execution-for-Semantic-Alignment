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

def snapshot(**kwargs):
    real_apps = ProjectState(**kwargs).real_apps
    return {'is_set': isinstance(real_apps, set), 'labels': sorted(real_apps)}

case('omitted', lambda: snapshot())
case('explicit_none', lambda: snapshot(real_apps=None))
case('empty_set', lambda: snapshot(real_apps=set()))
case('nonempty_set', lambda: snapshot(real_apps={'contenttypes', 'auth'}))
