from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.forms.widgets import Media

case('separate_chains', lambda: Media.merge([1, 2], [3, 4]))
case('shared_member', lambda: Media.merge([1, 2], [2, 3]))
