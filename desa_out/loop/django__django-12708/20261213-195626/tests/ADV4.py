from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, models


class Author(models.Model):
    name = models.CharField(max_length=20)

    class Meta:
        app_label = 'adv4'


class Book(models.Model):
    author = models.ForeignKey(Author, models.CASCADE)
    title = models.CharField(max_length=20)

    class Meta:
        app_label = 'adv4'
        unique_together = [('author', 'title')]
        index_together = [('author', 'title')]


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Author)
        editor.create_model(Book)


def state():
    with connection.cursor() as cursor:
        cons = connection.introspection.get_constraints(cursor, Book._meta.db_table)
    pair = [c for c in cons.values() if c['columns'] == ['author_id', 'title']]
    fk = any(c['foreign_key'] for c in cons.values() if c['columns'] == ['author_id'])
    return {'plain_index': any(c['index'] and not c['unique'] for c in pair),
            'unique': any(c['unique'] for c in pair),
            'fk': fk}


def remove():
    with connection.schema_editor() as editor:
        editor.alter_index_together(Book, [('author', 'title')], [])


case('setup', setup)
case('before_state', state)
case('remove_index_together', remove)
case('after_state', state)
