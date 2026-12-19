from desa_obs import case, observe
import xarray as xr

def run():
    cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})
    x = xr.DataArray([1, 1], dims='x', attrs={'attr': 'x'})
    y = xr.DataArray([0, 0], dims='x', attrs={'attr': 'y'})
    result = xr.where(cond, x, y, keep_attrs=True)
    observe('data_attrs', dict(result.attrs))
    observe('values', result.values.tolist())

case('documented_x_attribute_selection', lambda: run())
