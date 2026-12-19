from desa_obs import case, observe
import numpy as np
import xarray as xr


def scenario():
    ds = xr.Dataset({'y': ('z', np.arange(11)), 'lev': ('z', np.arange(11) * 10)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()
    first = source.swap_dims(z='lev')
    observe('first_sizes', dict(first.sizes))
    second = source.swap_dims({'z': 'lev'})
    return bool(second.identical(first))


case('second_matches_first', lambda: scenario())
