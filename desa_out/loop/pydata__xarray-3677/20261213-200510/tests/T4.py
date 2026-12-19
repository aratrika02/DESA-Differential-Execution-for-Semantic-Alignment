from desa_obs import case, observe
import xarray as xr


ds = xr.Dataset({'a': 0})
da = xr.DataArray(1, name='a')
case('dataarray_conflict', lambda: ds.merge(da))
