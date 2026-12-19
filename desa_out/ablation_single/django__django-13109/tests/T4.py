from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    LANGUAGE_CODE='en-us',
    USE_TZ=True,
)
django.setup()

from django.core.exceptions import ValidationError
from django.db import connection, models

class Article(models.Model):
    class Meta:
        app_label = 'contenttypes'

class FavoriteArticle(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)
Article.objects.create(id=1)

field = FavoriteArticle._meta.get_field('article')

def validate_missing():
    try:
        return field.validate(9999, FavoriteArticle(article_id=9999))
    except ValidationError as exc:
        observe('error_code', exc.code)
        observe('error_messages', exc.messages)
        observe('legacy_pk_param', (exc.params or {}).get('pk'))
        raise

case('missing_pk', lambda: validate_missing())
