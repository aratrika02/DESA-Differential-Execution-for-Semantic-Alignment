from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
django.setup()

from django.core.exceptions import ValidationError
from django.db import connection, models

class Article(models.Model):
    class Meta:
        app_label = 'contenttypes'

class FavoriteArticle(models.Model):
    optional = models.ForeignKey(Article, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    required = models.ForeignKey(Article, on_delete=models.CASCADE, related_name='+')

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)

def validate_required():
    try:
        return FavoriteArticle._meta.get_field('required').validate(None, FavoriteArticle())
    except ValidationError as error:
        observe('required_error_code', error.code)
        raise

case('optional_null', lambda: FavoriteArticle._meta.get_field('optional').validate(None, FavoriteArticle()))
case('required_null', lambda: validate_required())
