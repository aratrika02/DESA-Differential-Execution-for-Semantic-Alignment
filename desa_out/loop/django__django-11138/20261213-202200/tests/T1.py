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
from django.utils import timezone

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def run():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    dt = datetime.datetime(2011, 9, 2, 3, tzinfo=timezone.get_fixed_timezone(420))
    Event.objects.create(dt=dt)
    observe('app_date_matches', Event.objects.filter(dt__date=datetime.date(2011, 9, 1)).exists())
    observe('stored_date_matches', Event.objects.filter(dt__date=datetime.date(2011, 9, 2)).exists())

case('date_lookup', lambda: run())
