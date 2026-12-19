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

from django.apps.registry import Apps
from django.db import models
from django.db.migrations.state import ModelState, ProjectState


def related_model(state):
    registry = Apps()

    class TestModel(models.Model):
        ct = models.ForeignKey('contenttypes.ContentType', models.CASCADE)

        class Meta:
            app_label = 'migrations'
            apps = registry

    state.add_model(ModelState.from_model(TestModel))
    model = state.apps.get_model('migrations', 'TestModel')
    return model._meta.get_field('ct').remote_field.model._meta.label


case('target_with_real_app', lambda: related_model(ProjectState(real_apps={'contenttypes'})))
case('target_without_real_app', lambda: related_model(ProjectState()))
