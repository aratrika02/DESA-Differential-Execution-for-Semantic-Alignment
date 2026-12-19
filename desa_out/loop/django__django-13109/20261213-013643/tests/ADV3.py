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

archived = Article.objects.create(pk=1, archived=True)
FavoriteArticle.objects.create(article_id=archived.pk)

case('prefetched_pks', lambda: [o.article.pk for o in FavoriteArticle.objects.prefetch_related('article')])
case('prefetched_full_clean', lambda: FavoriteArticle.objects.prefetch_related('article').get().full_clean())
case('default_sees_archived', lambda: Article.objects.filter(pk=archived.pk).exists())
