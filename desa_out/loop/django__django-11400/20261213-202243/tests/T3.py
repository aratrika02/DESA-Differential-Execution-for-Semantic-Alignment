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
from django.contrib.admin.filters import RelatedOnlyFieldListFilter
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import models
from django.test import RequestFactory

class Author(models.Model):
    name = models.CharField(max_length=50)
    class Meta:
        app_label = 'admin_filters'
        ordering = ('name',)
    def __str__(self):
        return self.name

class Article(models.Model):
    title = models.CharField(max_length=50)
    author = models.ForeignKey(Author, models.CASCADE)
    class Meta:
        app_label = 'admin_filters'

class AuthorAdmin(ModelAdmin):
    ordering = ('-name',)

class ArticleAdmin(ModelAdmin):
    list_filter = (('author', RelatedOnlyFieldListFilter),)

def related_only_names():
    call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
    for name in ('Charlie', 'Alice', 'Bob'):
        author = Author.objects.create(name=name)
        Article.objects.create(title='Article by ' + name, author=author)
    request = RequestFactory().get('/')
    request.user = User.objects.create(username='admin', is_staff=True, is_superuser=True)
    site = AdminSite(name='repro_site')
    site.register(Author, AuthorAdmin)
    changelist = ArticleAdmin(Article, site).get_changelist_instance(request)
    spec = changelist.get_filters(request)[0][0]
    return [name for _, name in spec.lookup_choices]

case('related_only_names', lambda: related_only_names())
