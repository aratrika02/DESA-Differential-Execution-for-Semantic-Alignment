from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages', 'tests.admin_filters'],
    TEMPLATES=[{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'APP_DIRS': True, 'OPTIONS': {'context_processors': []}}],
    MIDDLEWARE=[], USE_TZ=True,
)
django.setup()

from django.contrib.admin import AdminSite, ModelAdmin
from django.contrib.admin.filters import RelatedFieldListFilter
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import models
from django.test import RequestFactory


class Sculptor(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'admin_filters'
        ordering = ('name',)

    def __str__(self):
        return self.name


class Statue(models.Model):
    title = models.CharField(max_length=50)
    sculptor = models.ForeignKey(Sculptor, models.CASCADE)

    class Meta:
        app_label = 'admin_filters'


class StatueAdmin(ModelAdmin):
    list_filter = (('sculptor', RelatedFieldListFilter),)


res = {}


def run():
    call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
    for n in ('Charlie', 'Alice', 'Bob'):
        s = Sculptor.objects.create(name=n)
        Statue.objects.create(title='S ' + n, sculptor=s)
    alice = Sculptor.objects.get(name='Alice')
    request = RequestFactory().get('/', {'sculptor__id__exact': str(alice.pk)})
    request.user = User.objects.create(username='admin', is_staff=True, is_superuser=True)
    ma = StatueAdmin(Statue, AdminSite(name='s'))
    cl = ma.get_changelist_instance(request)
    spec = cl.get_filters(request)[0][0]
    entries = list(spec.choices(cl))[1:]
    res['names'] = [str(e['display']) for e in entries]
    res['selected'] = [str(e['display']) for e in entries if e['selected']]
    res['count'] = cl.result_count
    return res['names']


case('run', run)
if 'names' in res:
    observe('sidebar_names', res['names'])
    observe('selected_names', res['selected'])
    observe('result_count', res['count'])
