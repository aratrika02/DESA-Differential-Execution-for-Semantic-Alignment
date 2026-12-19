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

from django.apps import apps as global_apps
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.migration import Migration
from django.db.migrations.state import ProjectState


def build_graph():
    graph = MigrationGraph()
    graph.add_node(('app', '0001_initial'), Migration('0001_initial', 'app'))
    return graph


def make(real_apps):
    state = build_graph().make_state(real_apps=real_apps)
    return sorted(state.real_apps)


case('make_state_list', lambda: make(['contenttypes']))
case('make_state_set', lambda: make({'contenttypes'}))
case('make_state_none', lambda: make(None))
case('from_apps_real_apps', lambda: sorted(ProjectState.from_apps(global_apps).real_apps))
