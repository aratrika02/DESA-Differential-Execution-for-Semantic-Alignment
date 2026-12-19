from desa_obs import case, observe
import xarray as xr


def merge_overwrite():
    ds = xr.Dataset({'a': 0, 'b': -1})
    da = xr.DataArray(1, name='b')
    return ds.merge(da, overwrite_vars='b').equals(xr.Dataset({'a': 0, 'b': 1}))


case('overwrite_merge', lambda: merge_overwrite())
