from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.utils.datastructures import OrderedSet

case('reverse_unique_members', lambda: list(reversed(OrderedSet([4, 8, 2, 8, 4]))))
