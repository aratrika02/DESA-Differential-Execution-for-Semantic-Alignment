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

class Profile(models.Model):
    article = models.OneToOneField(Article, on_delete=models.CASCADE)

    class Meta:
        app_label = 'contenttypes'

class ChildArticle(Article):
    extra = models.IntegerField(default=0)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(Article)
    editor.create_model(Profile)
    editor.create_model(ChildArticle)

archived = Article.objects.create(pk=1, archived=True)

case('o2o_full_clean_archived', lambda: Profile(article_id=archived.pk).full_clean())
case('o2o_full_clean_missing', lambda: Profile(article_id=9999).full_clean())

Profile.objects.create(article_id=archived.pk)
case('descriptor_pk', lambda: Profile.objects.get().article.pk)

ptr = ChildArticle._meta.get_field('article_ptr')
case('parent_link_validate', lambda: ptr.validate(archived.pk, ChildArticle()))
