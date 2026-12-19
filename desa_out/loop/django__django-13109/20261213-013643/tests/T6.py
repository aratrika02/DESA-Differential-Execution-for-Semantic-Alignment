from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
django.setup()

from django.db import connection, models

class ArticleManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(archived=False)

class Article(models.Model):
    archived = models.BooleanField(default=False)
    selectable = models.BooleanField(default=False)
    objects = ArticleManager()

    class Meta:
        app_label = 'contenttypes'

def selectable_articles():
    return {'selectable': True}

class FavoriteArticle(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, limit_choices_to=selectable_articles)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)

archived_allowed = Article.objects.create(archived=True, selectable=True)
archived_blocked = Article.objects.create(archived=True, selectable=False)
live_blocked = Article.objects.create(archived=False, selectable=False)
field = FavoriteArticle._meta.get_field('article')

def validate(article):
    return field.validate(article.pk, FavoriteArticle(article_id=article.pk))

case('archived_allowed', lambda: validate(archived_allowed))
case('archived_blocked', lambda: validate(archived_blocked))
case('live_blocked', lambda: validate(live_blocked))
