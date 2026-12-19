from desa_obs import case, observe
import xarray as xr

cond = xr.DataArray([1, 2, 3]) > 0
case('explicit_true', lambda: xr.where(cond, 1, 0, keep_attrs=True).values.tolist())
