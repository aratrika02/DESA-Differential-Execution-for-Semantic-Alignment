from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.utils.datastructures import OrderedSet


def exercise():
    items = OrderedSet()
    observe('empty_state', {'size': len(items), 'nonempty': bool(items)})
    items.add(8)
    items.add(3)
    items.discard(99)
    observe('after_missing_discard', {
        'items': list(items), 'size': len(items),
        'nonempty': bool(items), 'has_8': 8 in items,
    })
    items.remove(8)
    return {'items': list(items), 'size': len(items), 'has_8': 8 in items}


case('after_remove', lambda: exercise())
