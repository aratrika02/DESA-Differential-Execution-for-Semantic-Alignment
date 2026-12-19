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

class Product(models.Model):
    name = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        constraints = [models.UniqueConstraint(
            fields=['name'], name='unique_name', violation_error_message='Custom duplicate message.',
        )]

def duplicate():
    with connection.schema_editor() as editor:
        editor.create_model(Product)
    Product.objects.create(name='dup')
    try:
        Product(name='dup').full_clean()
    except ValidationError as exc:
        return {key: [[error.code, error.messages] for error in errors]
                for key, errors in exc.error_dict.items()}

case('legacy_field_error', lambda: duplicate())
