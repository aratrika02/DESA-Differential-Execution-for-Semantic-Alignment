"""Reproduce ordering problems in admin.RelatedFieldListFilter / RelatedOnlyFieldListFilter.

Issue:
 * RelatedFieldListFilter doesn't fall back to the related model's Meta.ordering
   (ordering stays an empty tuple unless the related model's ModelAdmin defines
   ordering).
 * RelatedOnlyFieldListFilter doesn't order the related model at all, even when
   ordering is defined on the related model's ModelAdmin.
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=[
        'django.contrib.admin',
        'django.contrib.auth',
        'django.contrib.contenttypes',
        'django.contrib.sessions',
        'django.contrib.messages',
        'tests.admin_filters',
    ],
    TEMPLATES=[{
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'APP_DIRS': True,
        'OPTIONS': {'context_processors': []},
    }],
    MIDDLEWARE=[],
    USE_TZ=True,
)
django.setup()

from django.contrib.admin import AdminSite, ModelAdmin  # noqa: E402
from django.contrib.admin.filters import (  # noqa: E402
    RelatedFieldListFilter, RelatedOnlyFieldListFilter,
)
from django.contrib.auth.models import User  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import models  # noqa: E402
from django.test import RequestFactory  # noqa: E402


# Models defined in the already-installed "admin_filters" test app so that the
# app registry accepts them without touching the repository.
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

    def __str__(self):
        return self.title


call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)

# Inserted in an order that differs from both pk order and Meta.ordering.
charlie = Author.objects.create(name='Charlie')
alice = Author.objects.create(name='Alice')
bob = Author.objects.create(name='Bob')
for author in (charlie, alice, bob):
    Article.objects.create(title='Article by %s' % author.name, author=author)

site = AdminSite(name='repro_site')
request_factory = RequestFactory()
request = request_factory.get('/')
request.user = User.objects.create_superuser('admin', 'admin@example.com', 'password')

failures = []


def check(label, actual, expected):
    print('%s: %r (expected %r)' % (label, actual, expected))
    if actual != expected:
        failures.append(label)


# ---------------------------------------------------------------------------
# 1. RelatedFieldListFilter must fall back to the related model's Meta.ordering
#    when the related model has no ModelAdmin (or one without ordering).
# ---------------------------------------------------------------------------
class ArticleAdmin(ModelAdmin):
    list_filter = (('author', RelatedFieldListFilter),)


model_admin = ArticleAdmin(Article, site)
changelist = model_admin.get_changelist_instance(request)
filterspec = changelist.get_filters(request)[0][0]
check(
    'RelatedFieldListFilter choices (no related ModelAdmin, Author.Meta.ordering=("name",))',
    [display for pk, display in filterspec.lookup_choices],
    ['Alice', 'Bob', 'Charlie'],
)

# ---------------------------------------------------------------------------
# 2. RelatedOnlyFieldListFilter must honour the related model's ModelAdmin
#    ordering.
# ---------------------------------------------------------------------------
class AuthorAdminWithOrdering(ModelAdmin):
    ordering = ('-name',)


site.register(Author, AuthorAdminWithOrdering)


class ArticleAdminRelatedOnly(ModelAdmin):
    list_filter = (('author', RelatedOnlyFieldListFilter),)


model_admin = ArticleAdminRelatedOnly(Article, site)
changelist = model_admin.get_changelist_instance(request)
filterspec = changelist.get_filters(request)[0][0]
check(
    'RelatedOnlyFieldListFilter choices (Author ModelAdmin ordering=("-name",))',
    [display for pk, display in filterspec.lookup_choices],
    ['Charlie', 'Bob', 'Alice'],
)

print()
if failures:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
