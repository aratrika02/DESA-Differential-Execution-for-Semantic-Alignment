from desa_obs import case, observe
import xarray as xr

data = xr.Dataset({'a': ('x', [1.0, 1.0, 1.0])})
weights = xr.DataArray([True, True, False], dims='x')
case('dataset_mean_a', lambda: data.weighted(weights).mean()['a'].values.item())
case('dataset_sum_of_weights_a', lambda: data.weighted(weights).sum_of_weights()['a'].values.item())
