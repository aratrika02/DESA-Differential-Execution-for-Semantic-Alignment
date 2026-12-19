import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth"],
    DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    },
    MEDIA_ROOT="/tmp/media",
    USE_TZ=True,
)
django.setup()

import random

from django.core.files.storage import FileSystemStorage, default_storage
from django.db import models

other_storage = FileSystemStorage(location="/media/other")


def get_storage():
    return default_storage


def get_storage_choice():
    return random.choice([default_storage, other_storage])


# 1) Callable that always returns default_storage (the case from the issue).
field = models.FileField(storage=get_storage)
name, path, args, kwargs = field.deconstruct()
print("callable returning default_storage -> deconstruct kwargs keys:", sorted(kwargs))
print("  'storage' in kwargs:", "storage" in kwargs)
missing_default = "storage" not in kwargs

# 2) Callable that returns a non-default storage (this case already works).
field2 = models.FileField(storage=lambda: other_storage)
name2, path2, args2, kwargs2 = field2.deconstruct()
print("callable returning other_storage -> deconstruct kwargs keys:", sorted(kwargs2))
print("  'storage' in kwargs:", "storage" in kwargs2)

# 3) The issue's random.choice scenario, with a fixed seed so it is deterministic.
random.seed(0)
results = []
for _ in range(6):
    f = models.FileField(storage=get_storage_choice)
    _, _, _, kw = f.deconstruct()
    results.append("storage" in kw)
print("random.choice callable: 'storage' kwarg present per deconstruct():", results)

if missing_default:
    print(
        "BUG: FileField.deconstruct() omitted the 'storage' kwarg for a callable "
        "that returns default_storage; expected kwargs['storage'] to be the "
        "callable get_storage."
    )
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
