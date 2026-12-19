import sys
import types

import django
from django.conf import settings

# Register a fake app module so that the models defined below belong to an
# installed app (needed for reverse relation names such as "chapters").
app_module = types.ModuleType("repro_app")
app_module.__path__ = ["/tmp/repro_app"]
sys.modules["repro_app"] = app_module

settings.configure(
    DEBUG=True,
    DATABASES={
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    },
    INSTALLED_APPS=["repro_app"],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models
from django.db.models import Count
from django.test.utils import CaptureQueriesContext


class Book(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = "repro_app"


class Chapter(models.Model):
    book = models.ForeignKey(Book, models.CASCADE, related_name="chapters")
    title = models.CharField(max_length=100)

    class Meta:
        app_label = "repro_app"


with connection.schema_editor() as editor:
    editor.create_model(Book)
    editor.create_model(Chapter)

b1 = Book.objects.create(name="b1")
b2 = Book.objects.create(name="b2")
Chapter.objects.create(book=b1, title="c1")
Chapter.objects.create(book=b1, title="c2")
Chapter.objects.create(book=b2, title="c3")


def count_sql(qs):
    with CaptureQueriesContext(connection) as ctx:
        value = qs.count()
    return value, ctx.captured_queries[0]["sql"]


plain_value, plain_sql = count_sql(Book.objects.all())
annotated_value, annotated_sql = count_sql(Book.objects.annotate(Count("chapters")))

print("Book.objects.count() =", plain_value)
print("  SQL:", plain_sql)
print()
print("Book.objects.annotate(Count('chapters')).count() =", annotated_value)
print("  SQL:", annotated_sql)
print()

# The Count('chapters') annotation is not referenced by any filter, other
# annotation or ordering, so it should be stripped from the count() query.
unused_annotation_in_sql = (
    "chapters__count" in annotated_sql.lower()
    or "group by" in annotated_sql.lower()
)

if unused_annotation_in_sql:
    print(
        "BUG: the count() query still contains the unused Count('chapters') "
        "annotation (extra JOIN / GROUP BY):"
    )
    print(annotated_sql)
    print("BUG_REPRODUCED")
else:
    print("The count() query does not contain the unused annotation.")
    print("BUG_NOT_REPRODUCED")
