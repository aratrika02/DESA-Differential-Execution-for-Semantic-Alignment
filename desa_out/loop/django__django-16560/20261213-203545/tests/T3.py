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
from django.db import connection, models
from django.db.models.functions import Lower

class Product(models.Model):
    name = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'

def violation():
    constraint = models.UniqueConstraint(
        Lower('name'), name='unique_lower_name',
        violation_error_code='duplicate_name', violation_error_message='Name is taken.',
    )
    with connection.schema_editor() as editor:
        editor.create_model(Product)
    Product.objects.create(name='Dup')
    try:
        constraint.validate(Product, Product(name='dup'))
    except ValidationError as exc:
        return [exc.code, exc.messages]

case('expression_violation', lambda: violation())
