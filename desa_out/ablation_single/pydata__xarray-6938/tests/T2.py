from desa_obs import case, observe
import numpy as np
import xarray as xr


def scenario():
    ds = xr.Dataset({'y': ('z', np.arange(11)), 'lev': ('z', np.arange(11) * 10)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev')
    swapped = source.swap_dims({'z': 'lev'})
    observe('source_coord_dims', list(source.coords['lev'].dims))
    observe('source_indexes', sorted(source.xindexes))
    return {'sizes': dict(swapped.sizes), 'lev_dims': list(swapped.coords['lev'].dims),
            'lev_indexed': 'lev' in swapped.xindexes}


case('result_layout', lambda: scenario())
