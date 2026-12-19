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
from django.db.models.functions import TruncDay
from django.utils import timezone

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def truncated_day():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    Event.objects.create(dt=datetime.datetime(2011, 9, 2, 3, tzinfo=timezone.get_fixed_timezone(420)))
    day = Event.objects.annotate(day=TruncDay('dt')).get().day
    return timezone.localtime(day, timezone.get_fixed_timezone(180)).isoformat()

case('truncated_in_nairobi', lambda: truncated_day())
