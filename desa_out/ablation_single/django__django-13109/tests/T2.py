from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models

class ArticleManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(archived=False)

class Article(models.Model):
    archived = models.BooleanField(default=False)
    objects = ArticleManager()

    class Meta:
        app_label = 'contenttypes'

class FavoriteArticle(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)
Article.objects.create(id=1, archived=True)
Article.objects.create(id=2)
field = FavoriteArticle._meta.get_field('article')
case('archived_pk', lambda: field.validate(1, FavoriteArticle(article_id=1)))
case('live_pk', lambda: field.validate(2, FavoriteArticle(article_id=2)))
