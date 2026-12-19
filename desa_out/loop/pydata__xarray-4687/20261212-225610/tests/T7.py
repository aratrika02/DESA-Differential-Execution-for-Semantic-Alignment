from desa_obs import case, observe
import xarray as xr

def run():
    cond = xr.DataArray([True, False], dims=['x'])
    x = xr.DataArray([1, 2], dims=['y'])
    result = xr.where(cond, x, 0)
    return {'is_dataarray': isinstance(result, xr.DataArray), 'dims': list(result.dims), 'values': result.values.tolist()}

case('broadcast', lambda: run())
