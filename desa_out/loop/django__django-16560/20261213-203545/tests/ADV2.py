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
    active = models.BooleanField()

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Product)
Product.objects.create(name='dup', active=True)

def mk():
    return models.UniqueConstraint(
        fields=['name'], condition=models.Q(active=True), name='unique_active_name',
        violation_error_code='dup_active', violation_error_message='Active name taken.',
    )

def violation():
    c = mk()
    try:
        c.validate(Product, Product(name='dup', active=True))
    except ValidationError as exc:
        return [exc.code, exc.messages]
    return 'no_error'

def satisfied():
    c = mk()
    try:
        c.validate(Product, Product(name='dup', active=False))
    except ValidationError:
        return 'raised'
    return 'no_error'

def deconstruct_default():
    c = models.UniqueConstraint(fields=['name'], condition=models.Q(active=True), name='u')
    return sorted(c.deconstruct()[2])

case('cond_violation', violation)
case('cond_satisfied', satisfied)
case('deconstruct_code', lambda: mk().deconstruct()[2].get('violation_error_code'))
case('deconstruct_keys_default', deconstruct_default)
