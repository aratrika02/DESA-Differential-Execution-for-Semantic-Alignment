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

def duplicate():
    class Product(models.Model):
        name = models.CharField(max_length=32)
        active = models.BooleanField()

        class Meta:
            app_label = 'repro'
            constraints = [models.UniqueConstraint(
                fields=['name'], condition=models.Q(active=True),
                name='unique_active_name', violation_error_code='duplicate_active_name',
            )]

    with connection.schema_editor() as editor:
        editor.create_model(Product)
    Product.objects.create(name='dup', active=True)
    try:
        Product(name='dup', active=True).full_clean()
    except ValidationError as exc:
        return {key: [error.code for error in errors] for key, errors in exc.error_dict.items()}

case('codes_by_key', lambda: duplicate())
