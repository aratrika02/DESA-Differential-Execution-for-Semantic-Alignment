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
from django.db.migrations.writer import MigrationWriter

class TextEnum(enum.Enum):
    FIRST_MEMBER = 'a-value'

class BinaryEnum(enum.Enum):
    FIRST_MEMBER = b'a-value'

class IntEnum(enum.IntEnum):
    SECOND_MEMBER = 2

case('text_source', lambda: MigrationWriter.serialize(TextEnum.FIRST_MEMBER)[0])
case('binary_source', lambda: MigrationWriter.serialize(BinaryEnum.FIRST_MEMBER)[0])
case('integer_source', lambda: MigrationWriter.serialize(IntEnum.SECOND_MEMBER)[0])
