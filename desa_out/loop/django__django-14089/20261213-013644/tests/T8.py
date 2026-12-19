from desa_obs import case, observe


def merge(*lists):
    from django.forms.widgets import Media
    return Media.merge(*lists)


case('merge_disjoint', lambda: merge([1, 2], [3, 4]))
case('merge_shared_item', lambda: merge([1, 2], [2, 3]))
