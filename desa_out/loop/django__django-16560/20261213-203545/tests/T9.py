from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db import models

def constraint():
    return models.BaseConstraint(
        name='base_name', violation_error_message='custom %(name)s message',
    )

def deconstructed():
    path, args, kwargs = constraint().deconstruct()
    return [path, list(args), kwargs]

case('cloned_message', lambda: constraint().clone().get_violation_error_message())
case('deconstructed', lambda: deconstructed())
