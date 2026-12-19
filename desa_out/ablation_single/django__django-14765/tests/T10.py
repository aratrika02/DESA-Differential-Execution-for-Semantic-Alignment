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

from django.apps import apps
from django.db.migrations.state import ProjectState

def registry_snapshot():
    state = ProjectState.from_apps(apps)
    return {'includes_content_type': ('contenttypes', 'contenttype') in state.models,
            'real_apps_is_set': isinstance(state.real_apps, set),
            'real_app_labels': sorted(state.real_apps)}

case('registry_snapshot', registry_snapshot)
