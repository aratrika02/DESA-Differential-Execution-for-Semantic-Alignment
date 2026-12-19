from desa_obs import case, observe
import xarray as xr


ds = xr.Dataset({'a': 0})
da = xr.DataArray([1, 2], dims='x')
case('unnamed_array', lambda: ds.merge(da))
