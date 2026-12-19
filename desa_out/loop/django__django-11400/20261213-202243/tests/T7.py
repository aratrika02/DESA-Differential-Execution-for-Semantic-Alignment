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
    def __str__(self):
        return self.name

class Article(models.Model):
    title = models.CharField(max_length=50)
    author = models.ForeignKey(Author, models.CASCADE)
    class Meta:
        app_label = 'admin_filters'

class ArticleAdmin(ModelAdmin):
    list_filter = (('author', RelatedOnlyFieldListFilter),)

def referenced_author_names():
    call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
    charlie = Author.objects.create(name='Charlie')
    Author.objects.create(name='Alice')
    bob = Author.objects.create(name='Bob')
    Article.objects.create(title='First', author=charlie)
    Article.objects.create(title='Second', author=charlie)
    Article.objects.create(title='Third', author=bob)
    request = RequestFactory().get('/')
    request.user = User.objects.create(username='admin', is_staff=True, is_superuser=True)
    changelist = ArticleAdmin(Article, AdminSite(name='repro_site')).get_changelist_instance(request)
    spec = changelist.get_filters(request)[0][0]
    return sorted(name for _, name in spec.lookup_choices)

case('referenced_author_names', lambda: referenced_author_names())
