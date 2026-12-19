from desa_obs import case, observe
from django.conf import settings

settings.configure(
    USE_I18N=True,
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
import django
django.setup()
from django.db import models
from django.db.migrations.writer import MigrationWriter

class TextChoices(models.TextChoices):
    A = 'A', 'A value'
    B = 'B', 'B value'

class IntegerChoices(models.IntegerChoices):
    A = 1, 'One'
    B = 2, 'Two'

def restore(field, raw_default):
    source, imports = MigrationWriter.serialize(field)
    scope = {}
    exec('\n'.join(sorted(imports)), scope)
    restored = eval(source, scope)
    return {
        'raw_default': type(restored.default) is type(raw_default) and restored.default == raw_default,
        'choices': [list(choice) for choice in restored.choices],
    }

case('text_choices_field', lambda: restore(models.CharField(max_length=1, default=TextChoices.B, choices=TextChoices.choices), 'B'))
case('integer_choices_field', lambda: restore(models.IntegerField(default=IntegerChoices.B, choices=IntegerChoices.choices), 2))
