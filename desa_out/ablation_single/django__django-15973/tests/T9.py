from desa_obs import case, observe
from django.conf import settings
settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.db import connection, models
from django.db.migrations.state import ModelState, ProjectState


def run():
    state = ProjectState()
    state.add_model(ModelState('catalog', 'Label', [('id', models.AutoField(primary_key=True))]))
    state.add_model(ModelState('catalog', 'Shelf', [
        ('id', models.AutoField(primary_key=True)),
        ('labels', models.ManyToManyField('catalog.Label')),
    ]))
    Label = state.apps.get_model('catalog', 'Label')
    Shelf = state.apps.get_model('catalog', 'Shelf')
    with connection.schema_editor() as editor:
        editor.create_model(Label)
        editor.create_model(Shelf)
    shelf = Shelf.objects.create()
    shelf.labels.add(Label.objects.create(id=8))
    return list(shelf.labels.order_by('pk').values_list('pk', flat=True))


case('implicit_relationship', lambda: run())
