from desa_obs import case, observe
from django.utils.dateparse import parse_duration

case('extra_component', lambda: parse_duration('1:2:3:4'))
case('empty_components', lambda: parse_duration('::'))
