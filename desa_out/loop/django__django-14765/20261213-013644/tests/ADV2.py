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
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ModelState, ProjectState


def thing(app, name):
    return ModelState(app, name, [('id', models.AutoField(primary_key=True))], {}, None)


def detect(real_apps):
    from_state = ProjectState(real_apps=real_apps)
    to_state = ProjectState(real_apps=real_apps)
    to_state.add_model(thing('testapp', 'Thing'))
    to_state.add_model(thing('otherapp', 'Other'))
    graph = MigrationLoader(None).graph
    changes = MigrationAutodetector(from_state, to_state)._detect_changes(graph=graph)
    return sorted(changes)


case('detect_set', lambda: detect({'testapp'}))
case('detect_tuple', lambda: detect(('testapp',)))
case('detect_none', lambda: detect(None))
