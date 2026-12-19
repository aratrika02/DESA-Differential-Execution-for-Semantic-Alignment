import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["django.contrib.contenttypes"],
    DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    },
    DEFAULT_AUTO_FIELD="__main__.MyBigAutoField",
)
django.setup()

from django.db import models
from django.test import override_settings


class MyBigAutoField(models.BigAutoField):
    pass


class MySmallAutoField(models.SmallAutoField):
    pass


print("issubclass(MyBigAutoField, models.AutoField) =", issubclass(MyBigAutoField, models.AutoField))
print("issubclass(MySmallAutoField, models.AutoField) =", issubclass(MySmallAutoField, models.AutoField))
print("isinstance(MyBigAutoField(), models.AutoField) =", isinstance(MyBigAutoField(), models.AutoField))

reproduced = False

# Scenario from the issue: DEFAULT_AUTO_FIELD points at a BigAutoField subclass.
try:
    class MyModel(models.Model):
        class Meta:
            app_label = "testapp"
except ValueError as e:
    print("ValueError while defining model with DEFAULT_AUTO_FIELD=__main__.MyBigAutoField:")
    print(str(e))
    if "must subclass AutoField" in str(e):
        reproduced = True

# Same for a SmallAutoField subclass.
try:
    with override_settings(DEFAULT_AUTO_FIELD="__main__.MySmallAutoField"):
        class MySmallModel(models.Model):
            class Meta:
                app_label = "testapp"
except ValueError as e:
    print("ValueError while defining model with DEFAULT_AUTO_FIELD=__main__.MySmallAutoField:")
    print(str(e))
    if "must subclass AutoField" in str(e):
        reproduced = True

if reproduced:
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
