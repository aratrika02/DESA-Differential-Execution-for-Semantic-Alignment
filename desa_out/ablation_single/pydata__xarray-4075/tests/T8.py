from desa_obs import case, observe
import numpy as np
import xarray as xr

data = xr.DataArray([1, 2])
integer = xr.DataArray([4, 6])
fractional = xr.DataArray([0.25, 0.75])
opposite = xr.DataArray([-1, 1])
case('integer_weight_mean', lambda: data.weighted(integer).mean().values.item())
case('integer_weight_total', lambda: data.weighted(integer).sum_of_weights().values.item())
case('fractional_weight_mean', lambda: data.weighted(fractional).mean().values.item())
case('fractional_weight_total', lambda: data.weighted(fractional).sum_of_weights().values.item())
case('cancelled_weight_total_is_nan', lambda: bool(np.isnan(data.weighted(opposite).sum_of_weights().values.item())))
