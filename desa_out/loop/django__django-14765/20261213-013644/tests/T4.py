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


def model_labels(state):
    return sorted(model._meta.label for model in state.apps.get_models())


case('omitted_models', lambda: model_labels(ProjectState()))
case('none_models', lambda: model_labels(ProjectState(real_apps=None)))
case('empty_set_models', lambda: model_labels(ProjectState(real_apps=set())))
