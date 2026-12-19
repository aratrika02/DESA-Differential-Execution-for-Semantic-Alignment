from desa_obs import case, observe
import xarray as xr


def merge_scalar():
    ds = xr.Dataset({'a': 0})
    da = xr.DataArray(1, name='b')
    result = ds.merge(da)
    return isinstance(result, xr.Dataset) and result.equals(xr.Dataset({'a': 0, 'b': 1}))


case('scalar_merge', lambda: merge_scalar())
