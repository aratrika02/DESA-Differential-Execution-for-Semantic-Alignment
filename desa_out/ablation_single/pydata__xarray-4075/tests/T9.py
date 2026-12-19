from desa_obs import case, observe
import xarray as xr

data = xr.DataArray([1.0, 1.0, 1.0], attrs={'units': 'm'})
weights = xr.DataArray([True, True, False])
case('mean_units', lambda: data.weighted(weights).mean(keep_attrs=True).attrs.get('units'))
