import warnings
from desa_obs import case, observe


def merge_conflict():
    from django.forms.widgets import Media
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        res = Media.merge([1, 2], [2, 1])
    return [res, len(w)]


def merge_many():
    from django.forms.widgets import Media
    return Media.merge([1, 2], [1, 3], [2, 3], [5, 7], [5, 6], [6, 7, 9], [8, 9])


case('merge_conflict', lambda: merge_conflict())
case('merge_many', lambda: merge_many())
