from desa_obs import case, observe
import numpy as np
import xarray as xr


def scenario():
    nz = 11
    y = np.linspace(0.0, 1.0, nz)
    lev = np.arange(nz) * 10
    ds = xr.Dataset(data_vars={'y': ('z', y), 'lev': ('z', lev)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()
    result = source.swap_dims(z='lev')
    expected = xr.Dataset(data_vars={'y': ('lev', y)}, coords={'lev': lev})
    observe('source_lev_dims', list(source['lev'].dims))
    observe('source_sizes', dict(source.sizes))
    observe('source_lev_is_data_var', 'lev' in source.data_vars)
    observe('result_matches_expected', result.identical(expected))


case('reported_swap', lambda: scenario())
