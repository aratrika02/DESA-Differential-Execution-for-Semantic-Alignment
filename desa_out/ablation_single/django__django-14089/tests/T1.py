from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.utils.datastructures import OrderedSet

case('reverse', lambda: list(reversed(OrderedSet([1, 2, 3]))))
