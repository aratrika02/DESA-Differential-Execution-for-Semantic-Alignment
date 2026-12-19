from desa_obs import case, observe
import numpy as np
import xarray as xr


def scenario():
    ds = xr.Dataset({'y': ('z', np.linspace(0.0, 1.0, 11)), 'lev': ('z', np.arange(11) * 10)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev').reset_coords()
    source.swap_dims(z='lev')
    observe('source_identical', bool(source.identical(ds)))
    observe('isel_sizes', dict(source.isel(z=0).sizes))
    return dict(source.sel(z=0).sizes)


case('sel_sizes', lambda: scenario())
