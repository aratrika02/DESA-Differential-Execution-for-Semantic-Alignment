from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.utils.datastructures import OrderedSet

keys = [None, 'middle', 0]
case('dict_reverse', lambda: list(reversed(dict.fromkeys(keys))))
case('ordered_set_reverse', lambda: list(reversed(OrderedSet(keys))))
