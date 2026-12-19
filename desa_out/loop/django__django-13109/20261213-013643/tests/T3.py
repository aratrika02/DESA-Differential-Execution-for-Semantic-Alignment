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
    slug = models.SlugField(unique=True)
    archived = models.BooleanField(default=False)
    objects = ArticleManager()

    class Meta:
        app_label = 'contenttypes'

class FavoriteArticle(models.Model):
    article = models.ForeignKey(Article, to_field='slug', on_delete=models.CASCADE)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)

archived = Article.objects.create(slug='archived-story', archived=True)
case('clean_archived_slug', lambda: FavoriteArticle(article_id=archived.slug).full_clean())
