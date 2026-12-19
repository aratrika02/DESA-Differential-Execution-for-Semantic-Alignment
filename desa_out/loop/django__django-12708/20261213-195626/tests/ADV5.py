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
        app_label = 'adv5'


class Book(models.Model):
    author = models.ForeignKey(Author, models.CASCADE)
    title = models.CharField(max_length=20)
    pages = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = 'adv5'
        unique_together = [('author', 'title')]
        index_together = [('author', 'title')]


def names(columns=None, **kwargs):
    with connection.schema_editor() as editor:
        return editor._constraint_names(Book, columns, **kwargs)


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Author)
        editor.create_model(Book)


def remove():
    with connection.schema_editor() as editor:
        editor.alter_index_together(Book, [('author', 'title')], [])


cols = ['author_id', 'title']
case('setup', setup)
case('pk_count', lambda: len(names(primary_key=True)))
case('fk_count', lambda: len(names(foreign_key=True)))
case('check_probe', lambda: len(names(check=True)) >= 0)
case('pair_index_count', lambda: len(names(cols, index=True)))
case('pair_plain_count', lambda: len(names(cols, index=True, unique=False)))
case('pair_unique_count', lambda: len(names(cols, unique=True)))
case('remove_index_together', remove)
case('after_plain_count', lambda: len(names(cols, index=True, unique=False)))
case('after_unique_count', lambda: len(names(cols, unique=True)))
