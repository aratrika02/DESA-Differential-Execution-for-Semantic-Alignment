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
field = FavoriteArticle._meta.get_field('article')

case('clean_fields_archived', lambda: FavoriteArticle(article_id=archived.pk).clean_fields())
case('field_clean_archived', lambda: field.clean(archived.pk, FavoriteArticle(article_id=archived.pk)))
case('field_clean_missing', lambda: field.clean(9999, FavoriteArticle(article_id=9999)))
case('clean_fields_excluded', lambda: FavoriteArticle(article_id=9999).clean_fields(exclude=['article']))
case('default_formfield_archived', lambda: field.formfield().clean(str(archived.pk)))
