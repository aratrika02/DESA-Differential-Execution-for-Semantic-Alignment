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

def make_state():
    state = ProjectState(real_apps={'contenttypes'})
    state.add_model(ModelState('migrations', 'Tag', [('id', models.AutoField(primary_key=True))]))
    return state

def clone_equals_original():
    state = make_state()
    return state.clone() == state

def different_real_apps_equal():
    state = make_state()
    return state == ProjectState(models=state.models, real_apps=set())

case('clone_equals_original', clone_equals_original)
case('different_real_apps_equal', different_real_apps_equal)
