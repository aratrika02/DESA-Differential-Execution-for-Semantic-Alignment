import datetime
import os
import sys

import django
from django.conf import settings

import django as django_pkg

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(django_pkg.__file__)))
TESTS_DIR = os.path.join(REPO_ROOT, "tests")
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

settings.configure(
    DEBUG=True,
    DATABASES={
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    },
    INSTALLED_APPS=[
        "django.contrib.contenttypes",
        "django.contrib.auth",
        "annotations",
    ],
    USE_TZ=True,
)

django.setup()

from django.apps import apps  # noqa: E402
from django.db import connection  # noqa: E402
from django.db.models import Value  # noqa: E402
from django.db.utils import OperationalError  # noqa: E402

from annotations.models import Book, Publisher  # noqa: E402

with connection.schema_editor() as schema_editor:
    for model in apps.get_app_config("annotations").get_models():
        schema_editor.create_model(model)

apress = Publisher.objects.create(name="Apress", num_awards=3)
sams = Publisher.objects.create(name="Sams", num_awards=1)
ph = Publisher.objects.create(name="Prentice Hall", num_awards=1)
mk = Publisher.objects.create(name="Morgan Kaufmann", num_awards=3)
baldwin = Publisher.objects.create(name="Jonathon Baldwin Books", num_awards=1)

Book.objects.create(
    isbn="159059725", name="The Definitive Guide to Django", pages=447,
    rating=4.5, price="30.00", publisher=apress, pubdate=datetime.date(2007, 12, 1),
)
Book.objects.create(
    isbn="013235613", name="Python Web Development with Django", pages=447,
    rating=4.0, price="29.99", publisher=ph, pubdate=datetime.date(2008, 11, 3),
)
Book.objects.create(
    isbn="013790395", name="Artificial Intelligence", pages=1132,
    rating=4.0, price="82.99", publisher=ph, pubdate=datetime.date(1995, 1, 1),
)
Book.objects.create(
    isbn="155860191", name="Paradigms of Artificial Intelligence Programming",
    pages=946, rating=4.0, price="75.00", publisher=mk,
    pubdate=datetime.date(1991, 10, 1),
)
Book.objects.create(
    isbn="155860824", name="Fundamentals of Database Systems", pages=1120,
    rating=4.0, price="85.00", publisher=sams, pubdate=datetime.date(2000, 1, 1),
)
Book.objects.create(
    isbn="159059999", name="Short Book", pages=100, rating=3.0, price="10.00",
    publisher=baldwin, pubdate=datetime.date(2010, 1, 1),
)

long_books_qs = (
    Book.objects.filter(pages__gt=400)
    .annotate(book_annotate=Value(1))
    .alias(book_alias=Value(1))
)
publisher_books_qs = Publisher.objects.filter(book__in=long_books_qs).values("name")

print("SQL:", publisher_books_qs.query)

try:
    result = list(publisher_books_qs)
except OperationalError as exc:
    print("OperationalError:", exc)
    print("BUG_REPRODUCED")
    sys.exit(0)

print("Result:", result)
expected = [
    {"name": "Apress"},
    {"name": "Sams"},
    {"name": "Prentice Hall"},
    {"name": "Morgan Kaufmann"},
]
if sorted(result, key=lambda r: r["name"]) != sorted(expected, key=lambda r: r["name"]):
    print("Wrong result, expected:", expected)
    print("BUG_REPRODUCED")
    sys.exit(0)

print("BUG_NOT_REPRODUCED")
