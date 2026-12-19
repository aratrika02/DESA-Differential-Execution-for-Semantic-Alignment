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

class Article(models.Model):
    class Meta:
        app_label = 'contenttypes'

class FavoriteArticle(models.Model):
    optional = models.ForeignKey(Article, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    required = models.ForeignKey(Article, on_delete=models.CASCADE, choices=[(1, 'First article')], related_name='+')

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)
Article.objects.create(id=1)
Article.objects.create(id=2)
optional = FavoriteArticle._meta.get_field('optional')
required = FavoriteArticle._meta.get_field('required')

def required_error(value):
    try:
        required.validate(value, FavoriteArticle(required_id=value))
    except ValidationError as exc:
        return exc.code
    return None

case('optional_none', lambda: optional.validate(None, FavoriteArticle()))
case('required_none_error', lambda: required_error(None))
case('disallowed_choice_error', lambda: required_error(2))
case('allowed_choice', lambda: required.validate(1, FavoriteArticle(required_id=1)))
