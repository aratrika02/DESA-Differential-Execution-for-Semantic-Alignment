from desa_obs import case, observe
import datetime
from django.conf import settings

settings.configure(
    DEBUG=True, USE_TZ=False, TIME_ZONE='Africa/Nairobi',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
import django
django.setup()
from django.db import connection, models
from django.db.models.functions import ExtractHour

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def run():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    dt = datetime.datetime(2011, 9, 1, 23)
    Event.objects.create(dt=dt)
    observe('naive_date_matches', Event.objects.filter(dt__date=dt.date()).exists())
    observe('naive_hour', Event.objects.annotate(h=ExtractHour('dt')).get().h)

case('timezone_disabled', lambda: run())
