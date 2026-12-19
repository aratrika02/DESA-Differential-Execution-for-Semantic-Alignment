from desa_obs import case, observe
import numpy as np
import xarray as xr


def build():
    nz = 11
    ds = xr.Dataset(data_vars={'y': ('z', np.linspace(0.0, 1.0, nz)), 'lev': ('z', np.arange(nz) * 10)})
    source = ds.swap_dims(z='lev').rename_dims(lev='z').reset_index('lev')
    return source


def scenario():
    source = build()
    da = source['y']
    res = da.swap_dims(z='lev')
    observe('source_da_lev_dims_after', list(da.coords['lev'].dims))
    observe('source_ds_lev_dims_after', list(source.variables['lev'].dims))
    observe('source_da_dims_after', list(da.dims))
    observe('result_sizes', dict(res.sizes))


def twice():
    source = build()
    da = source['y']
    da.swap_dims(z='lev')
    return dict(da.swap_dims(z='lev').sizes)


case('dataarray_swap_with_indexvariable_coord', lambda: scenario())
case('second_swap_sizes', lambda: twice())
