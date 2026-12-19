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

class ArticleDetail(models.Model):
    article = models.OneToOneField(Article, on_delete=models.CASCADE)

    class Meta:
        app_label = 'contenttypes'

class FeaturedArticle(Article):
    parent = models.OneToOneField(Article, on_delete=models.CASCADE, parent_link=True, primary_key=True, related_name='+')

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(ArticleDetail)
    editor.create_model(FeaturedArticle)
Article.objects.create(id=1, archived=True)
article_field = ArticleDetail._meta.get_field('article')
parent_field = FeaturedArticle._meta.get_field('parent')
case('archived_one_to_one', lambda: article_field.validate(1, ArticleDetail(article_id=1)))
case('parent_link_validate', lambda: parent_field.validate(9999, FeaturedArticle(parent_id=9999)))
