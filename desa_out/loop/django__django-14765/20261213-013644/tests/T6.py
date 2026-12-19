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


def clone_result():
    state = ProjectState(real_apps={'contenttypes'})
    clone = state.clone()
    return {
        'equal': clone == state,
        'real_model': clone.apps.get_model('contenttypes', 'ContentType')._meta.label,
    }


case('cloned_state', lambda: clone_result())
