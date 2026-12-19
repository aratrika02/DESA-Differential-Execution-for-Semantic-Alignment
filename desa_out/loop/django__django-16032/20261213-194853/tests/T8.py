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
from django.db.models import Value
from annotations.models import Author, Book, Publisher

with connection.schema_editor() as editor:
    for model in (Author, Publisher, Book):
        editor.create_model(model)
author = Author.objects.create(name='Author', age=34)
publisher = Publisher.objects.create(name='Press', num_awards=0)
for pk, name, pages in [(1, 'Short', 200), (2, 'Long', 500)]:
    Book.objects.create(pk=pk, isbn=str(pages).zfill(9), name=name, pages=pages, rating=4.0, price=Decimal('10.00'), contact=author, publisher=publisher, pubdate=datetime.date(2000, 1, 1))

def explicit_annotation():
    rhs = Book.objects.filter(pages__gt=400).annotate(chosen_pages=Value(200)).alias(book_alias=Value(1)).values('chosen_pages')
    return sorted(Book.objects.filter(pages__in=rhs).values_list('name', flat=True))

case('explicit_annotation', lambda: explicit_annotation())
