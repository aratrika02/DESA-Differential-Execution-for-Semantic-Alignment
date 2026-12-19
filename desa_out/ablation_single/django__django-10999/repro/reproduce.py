"""Reproduce: parse_duration() fails on negative durations with negative hours.

Issue: standard_duration_re's hours lookahead is `(?=\d+:\d+)` without `-?`,
so strings like '-1:-15:-30' don't match and parse_duration() returns None
instead of the expected timedelta.
"""
import datetime

from django.conf import settings

settings.configure(DEBUG=False, DATABASES={}, INSTALLED_APPS=[], USE_TZ=True)
import django  # noqa: E402

django.setup()

from django.utils.dateparse import parse_duration, standard_duration_re  # noqa: E402

CASES = [
    # (input, expected)
    ('-1:-15:-30', datetime.timedelta(hours=-1, minutes=-15, seconds=-30)),
    ('-1:-15:30', datetime.timedelta(hours=-1, minutes=-15, seconds=30)),
    ('-1:15:30', datetime.timedelta(hours=-1, minutes=15, seconds=30)),
    ('-15:30', datetime.timedelta(minutes=-15, seconds=30)),
    ('-4 15:30', datetime.timedelta(days=-4, minutes=15, seconds=30)),
    ('10:15:30', datetime.timedelta(hours=10, minutes=15, seconds=30)),
]

failures = []
for source, expected in CASES:
    match = standard_duration_re.match(source)
    result = parse_duration(source)
    print('parse_duration(%r) = %r (standard_duration_re matched: %s), expected %r'
          % (source, result, bool(match), expected))
    if result != expected:
        failures.append(source)

if failures:
    print('')
    print('Wrong/None results for: %s' % ', '.join(repr(f) for f in failures))
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
