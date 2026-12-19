import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import migrations, models
from django.db.migrations.optimizer import MigrationOptimizer

operations = [
    migrations.AddField(
        model_name="book",
        name="title",
        field=models.CharField(max_length=256, null=True),
    ),
    migrations.AlterField(
        model_name="book",
        name="title",
        field=models.CharField(max_length=128, null=True),
    ),
    migrations.AlterField(
        model_name="book",
        name="title",
        field=models.CharField(max_length=128, null=True, help_text="help"),
    ),
    migrations.AlterField(
        model_name="book",
        name="title",
        field=models.CharField(max_length=128, null=True, help_text="help", default=None),
    ),
]

optimizer = MigrationOptimizer()

# Sanity check: with the AddField included, everything collapses to the AddField.
full_result = optimizer.optimize(operations, "books")
print("optimize(all operations) ->", full_result)

# Direct check of AlterField.reduce against another AlterField on the same field.
direct = operations[1].reduce(operations[2], "books")
print("AlterField.reduce(AlterField) ->", direct)

# The reported problem: without the AddField, the AlterFields are not reduced.
result = optimizer.optimize(operations[1:], "books")
print("optimize(operations[1:]) ->", result)
print("number of operations after optimization:", len(result))
for op in result:
    print(
        "  ",
        type(op).__name__,
        "max_length=%r" % op.field.max_length,
        "help_text=%r" % op.field.help_text,
        "default=%r" % op.field.default,
    )

if len(result) == 1:
    print("BUG_NOT_REPRODUCED")
else:
    print("BUG_REPRODUCED")
