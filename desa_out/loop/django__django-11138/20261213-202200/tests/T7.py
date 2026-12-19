from desa_obs import case, observe
import datetime
from django.conf import settings

settings.configure(
    DEBUG=True, USE_TZ=True, TIME_ZONE='Africa/Nairobi',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'TIME_ZONE': 'Asia/Bangkok'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
import django
django.setup()
from django.db import connection, models
from django.db.models.functions import ExtractHour
from django.utils import timezone

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def extract_in_paris():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    Event.objects.create(dt=datetime.datetime(2011, 9, 2, 3, tzinfo=timezone.get_fixed_timezone(420)))
    with timezone.override('Europe/Paris'):
        paris = timezone.get_current_timezone()
    return Event.objects.annotate(h=ExtractHour('dt', tzinfo=paris)).get().h

case('explicit_zone_hour', lambda: extract_in_paris())
