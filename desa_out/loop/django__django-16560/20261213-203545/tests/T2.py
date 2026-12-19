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

def violation():
    constraint = models.CheckConstraint(
        check=models.Q(price__gte=0), name='price_gte_0',
        violation_error_code='invalid_price',
    )
    try:
        constraint.validate(Product, Product(price=-1))
    except ValidationError as exc:
        return [exc.code, exc.messages]

case('check_violation', lambda: violation())
