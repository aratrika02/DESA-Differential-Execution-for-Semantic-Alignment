import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
django.setup()

from django.contrib.admindocs.utils import replace_named_groups
from django.contrib.admindocs.views import simplify_regex

pattern = r'entries/(?P<pk>[^/.]+)/relationships/(?P<related_field>\w+)'
expected = r'entries/<pk>/relationships/<related_field>'

result = replace_named_groups(pattern)
print('replace_named_groups(%r)' % pattern)
print('  -> %r' % result)
print('  expected %r' % expected)

simplified = simplify_regex(pattern)
print('simplify_regex(%r)' % pattern)
print('  -> %r' % simplified)

# Workaround mentioned in the issue: a trailing '/' makes it work.
with_slash = pattern + '/'
print('replace_named_groups(%r)' % with_slash)
print('  -> %r' % replace_named_groups(with_slash))

if result != expected:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
