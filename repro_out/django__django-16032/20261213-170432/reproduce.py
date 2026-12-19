import datetime
import os
import sys
from decimal import Decimal

# Locate the repository checkout (the script may be run from anywhere).
REPO = "/testbed"
if not os.path.isdir(os.path.join(REPO, "django")):
    REPO = os.getcwd()
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tests"))

import django
from django.conf import settings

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
    USE_TZ=False,
)
django.setup()

from django.db import connection
from django.db.models import Value
from django.db.utils import OperationalError

from annotations.models import Author, Book, Publisher

with connection.schema_editor() as editor:
    editor.create_model(Author)
    editor.create_model(Publisher)
    editor.create_model(Book)

a1 = Author.objects.create(name="Adrian Holovaty", age=34)
a3 = Author.objects.create(name="Brad Dayley", age=45)
a4 = Author.objects.create(name="James Bennett", age=29)
a5 = Author.objects.create(name="Jeffrey Forcier", age=37)
a8 = Author.objects.create(name="Peter Norvig", age=57)

p1 = Publisher.objects.create(name="Apress", num_awards=3)
p2 = Publisher.objects.create(name="Sams", num_awards=1)
p3 = Publisher.objects.create(name="Prentice Hall", num_awards=7)
p4 = Publisher.objects.create(name="Morgan Kaufmann", num_awards=9)
Publisher.objects.create(name="Jonno's House of Books", num_awards=0)

Book.objects.create(
    isbn="159059725",
    name="The Definitive Guide to Django: Web Development Done Right",
    pages=447,
    rating=4.5,
    price=Decimal("30.00"),
    contact=a1,
    publisher=p1,
    pubdate=datetime.date(2007, 12, 6),
)
Book.objects.create(
    isbn="067232959",
    name="Sams Teach Yourself Django in 24 Hours",
    pages=528,
    rating=3.0,
    price=Decimal("23.09"),
    contact=a3,
    publisher=p2,
    pubdate=datetime.date(2008, 3, 3),
)
Book.objects.create(
    isbn="159059996",
    name="Practical Django Projects",
    pages=300,
    rating=4.0,
    price=Decimal("29.69"),
    contact=a4,
    publisher=p1,
    pubdate=datetime.date(2008, 6, 23),
)
Book.objects.create(
    isbn="013235613",
    name="Python Web Development with Django",
    pages=350,
    rating=4.0,
    price=Decimal("29.69"),
    contact=a5,
    publisher=p3,
    pubdate=datetime.date(2008, 11, 3),
)
Book.objects.create(
    isbn="013790395",
    name="Artificial Intelligence: A Modern Approach",
    pages=1132,
    rating=4.0,
    price=Decimal("82.80"),
    contact=a8,
    publisher=p3,
    pubdate=datetime.date(1995, 1, 15),
)
Book.objects.create(
    isbn="155860191",
    name=(
        "Paradigms of Artificial Intelligence Programming: Case Studies in "
        "Common Lisp"
    ),
    pages=946,
    rating=5.0,
    price=Decimal("75.00"),
    contact=a8,
    publisher=p4,
    pubdate=datetime.date(1992, 10, 15),
)

# The scenario from the issue: annotate() then alias(), used as the RHS of __in.
long_books_qs = (
    Book.objects.filter(
        pages__gt=400,
    )
    .annotate(book_annotate=Value(1))
    .alias(book_alias=Value(1))
)
publisher_books_qs = Publisher.objects.filter(book__in=long_books_qs).values("name")

print("SQL:", publisher_books_qs.query)

expected = [
    {"name": "Apress"},
    {"name": "Sams"},
    {"name": "Prentice Hall"},
    {"name": "Morgan Kaufmann"},
]

try:
    result = list(publisher_books_qs)
except OperationalError as exc:
    print("OperationalError:", exc)
    print("BUG_REPRODUCED")
    sys.exit(0)

print("Result:", result)
if sorted(result, key=lambda r: r["name"]) != sorted(expected, key=lambda r: r["name"]):
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
