from desa_obs import case, observe
import xarray as xr

cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})
y = xr.DataArray([0, 0], dims='x', attrs={'attr': 'y'})

def run():
    result = xr.where(cond, 1, y, keep_attrs=True)
    observe('scalar_x_values', result.values.tolist())
    return dict(result.attrs)

case('scalar_x_attrs', lambda: run())
