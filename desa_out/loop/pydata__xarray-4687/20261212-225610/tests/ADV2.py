from desa_obs import case, observe
import xarray as xr

def run():
    cond = xr.DataArray([True, False], dims='x').chunk()
    x = xr.DataArray([1, 2], dims='x', attrs={'units': 'm'}).chunk()
    result = xr.where(cond, x, 0)
    observe('dask_values', {'lazy': result.chunks is not None, 'values': result.compute().values.tolist()})
    return dict(result.attrs)

case('dask_attrs', lambda: run())
