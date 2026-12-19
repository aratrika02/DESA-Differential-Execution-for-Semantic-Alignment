import datetime

from django.conf import settings

settings.configure(
    USE_TZ=False,
    USE_I18N=False,
    INSTALLED_APPS=[],
    DATABASES={},
)

import django

django.setup()

from django.utils.dateformat import DateFormat

cases = [
    datetime.date(1, 1, 1),
    datetime.date(999, 12, 31),
    datetime.date(1000, 1, 1),
    datetime.date(1999, 1, 1),
]

bad = []
for value in cases:
    got = DateFormat(value).format('Y')
    expected = '%04d' % value.year
    print('date=%s  Y -> %r  (expected %r)' % (value, got, expected))
    if got != expected:
        bad.append((value, got, expected))

if bad:
    print('')
    print('DateFormat.Y() is not zero-padded to four digits for:')
    for value, got, expected in bad:
        print('  %s: got %r, expected %r' % (value, got, expected))
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
