"""Reproduce: translate_url() builds a wrong URL when an optional named group
in the URL pattern is absent from the matched URL.

The resolver returns kwargs containing None for the unmatched optional group
(e.g. {'foo': None}); translate_url() passes those kwargs straight to
reverse(), which renders the literal string 'None' into the URL.
"""
import sys
import types

from django.conf import settings

settings.configure(
    USE_I18N=True,
    LANGUAGE_CODE='en',
    LANGUAGES=[('en', 'English'), ('nl', 'Dutch')],
    ROOT_URLCONF='repro_urls',
    INSTALLED_APPS=[],
    DATABASES={},
    ALLOWED_HOSTS=['*'],
)

import django  # noqa: E402

django.setup()

from django.conf.urls.i18n import i18n_patterns  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.urls import re_path, resolve, translate_url  # noqa: E402
from django.utils import translation  # noqa: E402


def view(request):
    return HttpResponse('ok')


urlpatterns = i18n_patterns(
    # Optional named group: it may be absent from the matched URL.
    re_path(r'^optional/(?P<foo>\w+)?/?$', view, name='optional'),
)

urls_module = types.ModuleType('repro_urls')
urls_module.urlpatterns = urlpatterns
sys.modules['repro_urls'] = urls_module

with translation.override('en'):
    match = resolve('/en/optional/')
    print('resolve("/en/optional/").kwargs ->', match.kwargs)

    result = translate_url('/en/optional/', 'nl')
    expected = '/nl/optional/'
    print("translate_url('/en/optional/', 'nl') ->", repr(result))
    print('expected                          ->', repr(expected))

    # Sanity check: when the optional group is present, translation is fine.
    result_with_group = translate_url('/en/optional/bar/', 'nl')
    print("translate_url('/en/optional/bar/', 'nl') ->", repr(result_with_group))

if result != expected:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
