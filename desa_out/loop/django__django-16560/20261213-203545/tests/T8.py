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

from django.core.exceptions import ValidationError
from django.db import models

class Product(models.Model):
    price = models.IntegerField()

    class Meta:
        app_label = 'repro'

def validate(price, exclude=None):
    constraint = models.CheckConstraint(
        check=models.Q(price__gte=0), name='price_gte_0',
        violation_error_message='Check %(name)s failed.',
    )
    return constraint.validate(Product, Product(price=price), exclude=exclude)

def violation():
    try:
        validate(-1)
    except ValidationError as exc:
        return [exc.code, exc.messages]

case('uncoded_violation', lambda: violation())
case('satisfied', lambda: validate(0))
case('excluded', lambda: validate(-1, exclude={'price'}))
