from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
django.setup()

from django.core.exceptions import ValidationError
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

live = Article.objects.create(pk=2)
field = FavoriteArticle._meta.get_field('article')

def validate_missing():
    try:
        return field.validate(9999, FavoriteArticle(article_id=9999))
    except ValidationError as error:
        observe('missing_messages', error.messages)
        raise

case('validate_live', lambda: field.validate(live.pk, FavoriteArticle(article_id=live.pk)))
case('validate_missing', lambda: validate_missing())
