from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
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

archived = Article.objects.create(pk=1, archived=True)
live = Article.objects.create(pk=2, archived=False)
case('default_choice_ids', lambda: list(FavoriteArticleForm().fields['article'].queryset.order_by('pk').values_list('pk', flat=True)))
case('archived_form_is_valid', lambda: FavoriteArticleForm(data={'article': archived.pk}).is_valid())
case('live_form_is_valid', lambda: FavoriteArticleForm(data={'article': live.pk}).is_valid())
