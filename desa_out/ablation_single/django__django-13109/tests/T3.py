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

from django.core.exceptions import ValidationError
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
Article.objects.create(slug='old-story', archived=True)

case('archived_slug_full_clean', lambda: FavoriteArticle(article_id='old-story').full_clean())
case('archived_slug_related_access', lambda: FavoriteArticle(article_id='old-story').article.slug)

def clean_missing():
    try:
        return FavoriteArticle(article_id='absent').full_clean()
    except ValidationError as exc:
        observe('missing_slug_messages', exc.message_dict.get('article', []))
        raise

case('missing_slug_full_clean', lambda: clean_missing())
