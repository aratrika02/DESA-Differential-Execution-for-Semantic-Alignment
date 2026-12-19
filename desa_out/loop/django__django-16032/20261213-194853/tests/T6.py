from desa_obs import case, observe
import datetime
import os
import sys
from decimal import Decimal

sys.dont_write_bytecode = True
repo = '/testbed' if os.path.isdir('/testbed/django') else os.getcwd()
sys.path[:0] = [repo, os.path.join(repo, 'tests')]
import django
from django.conf import settings
settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', 'annotations'], USE_TZ=False)
django.setup()

from django.db import connection
from django.db.models import F, Value
from annotations.models import Author, Book, Publisher

with connection.schema_editor() as editor:
    for model in (Author, Publisher, Book):
        editor.create_model(model)
author = Author.objects.create(name='Author', age=34)
publisher = Publisher.objects.create(name='Press', num_awards=0)
Book.objects.create(isbn='000000001', name='Long', pages=500, rating=4.0, price=Decimal('10.00'), contact=author, publisher=publisher, pubdate=datetime.date(2000, 1, 1))

rhs = Book.objects.filter(pages__gt=400).annotate(is_book=Value(1)).alias(is_book_alias=F('is_book'))
def original_book():
    book = rhs.get()
    return {'name': book.name, 'annotation': getattr(book, 'is_book', None), 'alias_exposed': hasattr(book, 'is_book_alias')}

case('use_as_rhs', lambda: list(Publisher.objects.filter(book__in=rhs).values_list('name', flat=True)))
case('original_book', lambda: original_book())
