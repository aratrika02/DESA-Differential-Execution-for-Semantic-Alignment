from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import models


def keys_from_mixin_link():
    class Place(models.Model):
        class Meta:
            app_label = 'reproapp_abstract_link'

    class LinkMixin(models.Model):
        parent = models.OneToOneField(Place, on_delete=models.CASCADE, parent_link=True)

        class Meta:
            abstract = True
            app_label = 'reproapp_abstract_link'

    class MixinFirst(LinkMixin, Place):
        class Meta:
            app_label = 'reproapp_abstract_link'

    class ConcreteFirst(Place, LinkMixin):
        class Meta:
            app_label = 'reproapp_abstract_link'

    return [MixinFirst(parent_id=17).pk, ConcreteFirst(parent_id=19).pk]


case('keys_from_mixin_link', lambda: keys_from_mixin_link())
