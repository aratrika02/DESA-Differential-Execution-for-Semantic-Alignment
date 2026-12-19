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

from django.db import models
from django.db.migrations.state import ModelState, ProjectState

def target_label(**kwargs):
    state = ProjectState(**kwargs)
    state.add_model(ModelState('migrations', 'TestModel', [
        ('id', models.AutoField(primary_key=True)),
        ('ct', models.ForeignKey('contenttypes.ContentType', models.CASCADE)),
    ]))
    model = state.apps.get_model('migrations', 'TestModel')
    return model._meta.get_field('ct').remote_field.model._meta.label_lower

case('without_real_app', lambda: target_label())
case('with_real_app', lambda: target_label(real_apps={'contenttypes'}))
