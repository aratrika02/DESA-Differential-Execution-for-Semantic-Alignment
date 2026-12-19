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


class Cartographer(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'admin_filters'
        ordering = ('name',)

    def __str__(self):
        return self.name


class MapSheet(models.Model):
    title = models.CharField(max_length=50)
    cartographer = models.ForeignKey(Cartographer, models.CASCADE)

    class Meta:
        app_label = 'admin_filters'


class CartographerAdminDesc(ModelAdmin):
    ordering = ('-name',)


class MapSheetAdmin(ModelAdmin):
    list_filter = (('cartographer', RelatedFieldListFilter),)


call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
for n in ('Charlie', 'Alice', 'Bob'):
    c = Cartographer.objects.create(name=n)
    MapSheet.objects.create(title='M ' + n, cartographer=c)
user = User.objects.create(username='admin', is_staff=True, is_superuser=True)
request = RequestFactory().get('/')
request.user = user


def make(admin_class):
    site = AdminSite(name='s')
    site.register(Cartographer, admin_class)
    return MapSheetAdmin(MapSheet, site)


def form_choices(admin_class):
    ma = make(admin_class)
    db_field = MapSheet._meta.get_field('cartographer')
    ff = ma.formfield_for_foreignkey(db_field, request)
    return [str(label) for _, label in list(ff.choices)[1:]]


def filter_choices(admin_class):
    ma = make(admin_class)
    cl = ma.get_changelist_instance(request)
    spec = cl.get_filters(request)[0][0]
    return [n for _, n in spec.lookup_choices]


case('form_choices_no_ordering', lambda: form_choices(ModelAdmin))
case('form_choices_admin_desc', lambda: form_choices(CartographerAdminDesc))
case('filter_choices_no_ordering', lambda: filter_choices(ModelAdmin))
