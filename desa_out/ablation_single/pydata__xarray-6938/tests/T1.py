from desa_obs import case, observe
import numpy as np
import xarray as xr


def scenario():
    nz = 11
    y = np.linspace(0.0, 1.0, nz)
    lev = np.arange(nz) * 10
    ds = xr.Dataset(data_vars={'y': ('z', y), 'lev': ('z', lev)})
    ds2 = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()
    observe('lev_dims_before', list(ds2['lev'].dims))
    swapped = ds2.swap_dims(z='lev')
    observe('lev_dims_after', list(ds2['lev'].dims))
    observe('source_sizes_after', dict(ds2.sizes))
    observe('source_data_vars_after', sorted(ds2.data_vars))
    expected = xr.Dataset({'y': ('lev', y)}, coords={'lev': lev})
    return bool(swapped.identical(expected))


case('matches_expected', lambda: scenario())
