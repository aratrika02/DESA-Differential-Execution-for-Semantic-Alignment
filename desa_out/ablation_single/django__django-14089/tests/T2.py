from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.utils.datastructures import OrderedSet

case('empty', lambda: list(reversed(OrderedSet())))
case('singleton', lambda: list(reversed(OrderedSet([7]))))
