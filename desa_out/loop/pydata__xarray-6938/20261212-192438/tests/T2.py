from desa_obs import case, observe
import numpy as np
import xarray as xr


def scenario():
    nz = 11
    ds = xr.Dataset(data_vars={'y': ('z', np.linspace(0.0, 1.0, nz)), 'lev': ('z', np.arange(nz) * 10)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev')
    result = source.swap_dims({'z': 'lev'})
    observe('source_lev_dims', list(source['lev'].dims))
    observe('source_lev_is_non_index_coord', 'lev' in source.coords and 'lev' not in source.xindexes)
    observe('result_sizes', dict(result.sizes))


case('swap_to_non_index_coordinate', lambda: scenario())
