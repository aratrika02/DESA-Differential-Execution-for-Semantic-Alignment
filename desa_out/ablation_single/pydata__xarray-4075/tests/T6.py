from desa_obs import case, observe
import xarray as xr

weights = xr.DataArray([True, True, False])
mixed = xr.DataArray([True, False, True])
selected_true = xr.DataArray([True, True, False])
case('mean_with_one_selected_true', lambda: mixed.weighted(weights).mean().values.item())
case('mean_with_two_selected_true', lambda: selected_true.weighted(weights).mean().values.item())
