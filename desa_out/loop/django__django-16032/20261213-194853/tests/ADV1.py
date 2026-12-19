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
for name, pages in [('Short', 200), ('Long', 500)]:
    publisher = Publisher.objects.create(name=name, num_awards=0)
    Book.objects.create(isbn=str(pages).zfill(9), name=name, pages=pages, rating=4.0, price=Decimal('10.00'), contact=author, publisher=publisher, pubdate=datetime.date(2000, 1, 1))

def make_rhs():
    return Book.objects.filter(pages__gt=400).annotate(book_annotate=Value(1)).alias(book_alias=Value(1)).order_by('pk')[:1]

def related_exact():
    return sorted(Publisher.objects.filter(book=make_rhs()).values_list('name', flat=True))

def pk_exact():
    return sorted(Book.objects.filter(pk=make_rhs()).values_list('name', flat=True))

case('related_exact', lambda: related_exact())
case('pk_exact', lambda: pk_exact())
