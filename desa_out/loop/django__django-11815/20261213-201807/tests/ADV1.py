from desa_obs import case, observe
import enum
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


class Color(enum.Enum):
    RED_MEMBER = 'r-value'
    BLUE_MEMBER = 'b-value'


def src(value):
    return MigrationWriter.serialize(value)[0]


def rt(value):
    source, imports = MigrationWriter.serialize(value)
    scope = {}
    exec('\n'.join(sorted(imports)), scope)
    return eval(source, scope) == value


LST = [Color.RED_MEMBER, Color.BLUE_MEMBER]
DCT = {Color.BLUE_MEMBER: Color.RED_MEMBER}

case('list_source', lambda: src(LST))
case('dict_source', lambda: src(DCT))
case('choices_field_source', lambda: src(models.CharField(max_length=10, choices=[(m.value, m) for m in Color])))
case('list_round_trip', lambda: rt(LST))
case('dict_round_trip', lambda: rt(DCT))
