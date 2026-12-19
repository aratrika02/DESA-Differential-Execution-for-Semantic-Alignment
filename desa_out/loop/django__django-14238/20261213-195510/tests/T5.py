from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models

class MyBigAutoField(models.BigAutoField):
    pass

class MySmallAutoField(models.SmallAutoField):
    pass

builtins = (models.BigAutoField, models.SmallAutoField)
custom = (MyBigAutoField, MySmallAutoField)
case('builtin_subclass_checks', lambda: [issubclass(cls, models.AutoField) for cls in builtins])
case('builtin_instance_checks', lambda: [isinstance(cls(), models.AutoField) for cls in builtins])
case('custom_instance_checks', lambda: [isinstance(cls(), models.AutoField) for cls in custom])
