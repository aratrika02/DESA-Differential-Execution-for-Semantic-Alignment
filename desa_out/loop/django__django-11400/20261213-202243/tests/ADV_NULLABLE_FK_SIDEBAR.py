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


class Poet(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'admin_filters'
        ordering = ('name',)

    def __str__(self):
        return self.name


class Poem(models.Model):
    title = models.CharField(max_length=50)
    poet = models.ForeignKey(Poet, models.SET_NULL, null=True, blank=True)

    class Meta:
        app_label = 'admin_filters'


class PoemAdmin(ModelAdmin):
    list_filter = (('poet', RelatedFieldListFilter),)


def sidebar():
    call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
    for n in ('Charlie', 'Alice', 'Bob'):
        p = Poet.objects.create(name=n)
        Poem.objects.create(title='P ' + n, poet=p)
    Poem.objects.create(title='Anon', poet=None)
    request = RequestFactory().get('/')
    request.user = User.objects.create(username='admin', is_staff=True, is_superuser=True)
    ma = PoemAdmin(Poem, AdminSite(name='s'))
    cl = ma.get_changelist_instance(request)
    spec = cl.get_filters(request)[0][0]
    return [str(c['display']) for c in spec.choices(cl)]


res = {}


def run():
    res['d'] = sidebar()
    return res['d']


case('sidebar_all', run)
d = res.get('d')
if d is not None:
    observe('named_choices', d[1:-1])
    observe('first_display', d[0])
    observe('total_entries', len(d))
