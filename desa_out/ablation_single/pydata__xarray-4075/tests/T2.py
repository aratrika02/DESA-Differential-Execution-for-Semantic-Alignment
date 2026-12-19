from desa_obs import case, observe
import xarray as xr

data = xr.DataArray([1.0, 1.0, 1.0])
weights = xr.DataArray([True, True, True])
case('mean', lambda: data.weighted(weights).mean().values.item())
case('sum_of_weights', lambda: data.weighted(weights).sum_of_weights().values.item())
