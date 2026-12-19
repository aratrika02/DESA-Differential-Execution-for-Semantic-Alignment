from desa_obs import case, observe
import datetime
from django.conf import settings

settings.configure(
    DEBUG=True, USE_TZ=True, TIME_ZONE='Africa/Nairobi',
    DATABASES={
        'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'},
        'legacy': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'TIME_ZONE': 'Asia/Bangkok'},
    },
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
import django
django.setup()
from django.db import connections, models
from django.utils import timezone

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def matches(alias):
    with connections[alias].schema_editor() as editor:
        editor.create_model(Event)
    events = Event.objects.using(alias)
    dt = datetime.datetime(2011, 9, 2, 3, tzinfo=timezone.get_fixed_timezone(420))
    events.create(dt=dt)
    return events.filter(dt__date=datetime.date(2011, 9, 1)).exists()

case('default_alias_matches', lambda: matches('default'))
case('legacy_alias_matches', lambda: matches('legacy'))
