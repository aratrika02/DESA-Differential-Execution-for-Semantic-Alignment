from desa_obs import case, observe
import sys
import warnings
sys.dont_write_bytecode = True

from django.forms.widgets import Media


def merge_conflict():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', RuntimeWarning)
        result = Media.merge([1, 2], [2, 1])
    observe('runtime_warning', any(issubclass(w.category, RuntimeWarning) for w in caught))
    return result


case('fallback_order', lambda: merge_conflict())
