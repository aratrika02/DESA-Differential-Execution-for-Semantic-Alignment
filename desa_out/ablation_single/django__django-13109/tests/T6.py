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
    number = models.IntegerField()
    objects = ArticleManager()

    class Meta:
        app_label = 'contenttypes'

def allowed_articles():
    return {'number': 10}

class FavoriteArticle(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, limit_choices_to=allowed_articles)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)
Article.objects.create(id=1, archived=True, number=10)
Article.objects.create(id=2, archived=True, number=11)
Article.objects.create(id=3, number=10)
Article.objects.create(id=4, number=11)
field = FavoriteArticle._meta.get_field('article')

def validate(pk):
    return field.validate(pk, FavoriteArticle(article_id=pk))

case('archived_allowed', lambda: validate(1))
case('archived_disallowed', lambda: validate(2))
case('live_allowed', lambda: validate(3))
case('live_disallowed', lambda: validate(4))
