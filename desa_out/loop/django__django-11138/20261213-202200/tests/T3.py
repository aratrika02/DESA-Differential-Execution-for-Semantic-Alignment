from desa_obs import case, observe
import datetime
from django.conf import settings

settings.configure(
    DEBUG=True, USE_TZ=True, TIME_ZONE='Europe/Paris',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'TIME_ZONE': 'Europe/Paris'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
import django
django.setup()
from django.db import connection, models
from django.utils import timezone

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def matches():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    dt = timezone.make_aware(datetime.datetime(2017, 7, 6, 23, 30))
    Event.objects.create(dt=dt)
    return Event.objects.filter(dt__date=dt.date()).exists()

case('same_zone_date_matches', lambda: matches())
