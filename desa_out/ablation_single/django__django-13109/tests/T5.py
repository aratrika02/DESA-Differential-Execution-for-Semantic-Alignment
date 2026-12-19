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
from django.forms import ModelForm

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

class FavoriteArticleForm(ModelForm):
    class Meta:
        model = FavoriteArticle
        fields = '__all__'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(FavoriteArticle)
Article.objects.create(id=1, archived=True)
Article.objects.create(id=2)

case('default_form_choice_ids', lambda: sorted(FavoriteArticleForm().fields['article'].queryset.values_list('pk', flat=True)))
case('default_form_archived_valid', lambda: FavoriteArticleForm(data={'article': '1'}).is_valid())
case('default_form_live_valid', lambda: FavoriteArticleForm(data={'article': '2'}).is_valid())
