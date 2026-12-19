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
for name, page_counts in [('Apress', [447, 300]), ('Sams', [528]), ('Prentice Hall', [350, 1132]), ('Morgan Kaufmann', [946]), ("Jonno's House of Books", [])]:
    publisher = Publisher.objects.create(name=name, num_awards=0)
    for pages in page_counts:
        Book.objects.create(isbn=str(pages).zfill(9), name=f'Book {pages}', pages=pages, rating=4.0, price=Decimal('30.00'), contact=author, publisher=publisher, pubdate=datetime.date(2007, 12, 6))

def publisher_names():
    rhs = Book.objects.filter(pages__gt=400).annotate(book_annotate=Value(1)).alias(book_alias=Value(1))
    return sorted(Publisher.objects.filter(book__in=rhs).values('name'), key=lambda row: row['name'])

case('publishers', lambda: publisher_names())
