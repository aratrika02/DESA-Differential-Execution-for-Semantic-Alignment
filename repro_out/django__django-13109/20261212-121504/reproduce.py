"""Reproduce: ForeignKey.validate() uses _default_manager instead of _base_manager.

Scenario from the issue: a model with a default manager that filters out
archived rows, and a ModelForm that deliberately sets the FK field's queryset
to the base manager so archived rows can be selected.  Validation of the form
still fails because ForeignKey.validate() queries the default manager.
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        }
    },
    INSTALLED_APPS=[
        'django.contrib.contenttypes',
        'django.contrib.auth',
    ],
    USE_TZ=True,
)

django.setup()

from django.core.exceptions import ValidationError
from django.db import connection, models
from django.forms import ModelForm


class ArticleManager(models.Manager):
    def get_queryset(self):
        qs = super().get_queryset()
        return qs.filter(archived=False)


class Article(models.Model):
    title = models.CharField(max_length=100)
    archived = models.BooleanField(default=False)

    # Don't include archived articles by default.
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

archived = Article.objects.create(title='Archived article', archived=True)
print('Created archived article with pk=%s' % archived.pk)
print('Article.objects.count() =', Article.objects.count())
print('Article._base_manager.count() =', Article._base_manager.count())


class FavoriteArticleForm(ModelForm):
    class Meta:
        model = FavoriteArticle
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Use the base manager instead of the default manager to allow
        # archived articles.
        self.fields['article'].queryset = Article._base_manager.all()


form = FavoriteArticleForm(data={'article': archived.pk})
is_valid = form.is_valid()
print('form.is_valid() =', is_valid)
if not is_valid:
    print('form.errors =', form.errors.as_data())

# Field-level validation, as called by Model.full_clean()/form validation.
field = FavoriteArticle._meta.get_field('article')
field_error = None
try:
    field.validate(archived.pk, FavoriteArticle())
except ValidationError as e:
    field_error = e
print('ForeignKey.validate() raised:', field_error)

if not is_valid:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
