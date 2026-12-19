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

class Author(models.Model):
    name = models.CharField(max_length=50)
    class Meta:
        app_label = 'admin_filters'

class Article(models.Model):
    title = models.CharField(max_length=50)
    author = models.ForeignKey(Author, models.CASCADE, related_name='articles')
    class Meta:
        app_label = 'admin_filters'
        ordering = ('title',)
    def __str__(self):
        return self.title

class AuthorAdmin(ModelAdmin):
    list_filter = (('articles', RelatedFieldListFilter),)

def reverse_article_titles():
    call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
    for name in ('Charlie', 'Alice', 'Bob'):
        author = Author.objects.create(name=name)
        Article.objects.create(title='A by ' + name, author=author)
    request = RequestFactory().get('/')
    request.user = User.objects.create(username='admin', is_staff=True, is_superuser=True)
    changelist = AuthorAdmin(Author, AdminSite(name='repro_site')).get_changelist_instance(request)
    spec = changelist.get_filters(request)[0][0]
    return [title for _, title in spec.lookup_choices]

case('reverse_article_titles', lambda: reverse_article_titles())
