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
from django.contrib.admin.filters import RelatedFieldListFilter, RelatedOnlyFieldListFilter
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import models
from django.test import RequestFactory


class Writer(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'admin_filters'
        ordering = ('name',)

    def __str__(self):
        return self.name


class Volume(models.Model):
    title = models.CharField(max_length=50)
    writers = models.ManyToManyField(Writer)

    class Meta:
        app_label = 'admin_filters'


call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
vol = Volume.objects.create(title='V')
for n in ('Charlie', 'Alice', 'Bob'):
    vol.writers.add(Writer.objects.create(name=n))
user = User.objects.create(username='admin', is_staff=True, is_superuser=True)


class WriterAdminDesc(ModelAdmin):
    ordering = ('-name',)


def run(filter_class, admin_class):
    class VolumeAdmin(ModelAdmin):
        list_filter = (('writers', filter_class),)
    site = AdminSite(name='s')
    if admin_class is not None:
        site.register(Writer, admin_class)
    ma = VolumeAdmin(Volume, site)
    request = RequestFactory().get('/')
    request.user = user
    cl = ma.get_changelist_instance(request)
    spec = cl.get_filters(request)[0][0]
    field = Volume._meta.get_field('writers')
    return [n for _, n in spec.field_choices(field, request, ma)]


case('m2m_plain_unregistered', lambda: run(RelatedFieldListFilter, None))
case('m2m_related_only_default', lambda: run(RelatedOnlyFieldListFilter, ModelAdmin))
case('m2m_related_only_admin_desc', lambda: run(RelatedOnlyFieldListFilter, WriterAdminDesc))
case('m2m_plain_admin_desc', lambda: run(RelatedFieldListFilter, WriterAdminDesc))
