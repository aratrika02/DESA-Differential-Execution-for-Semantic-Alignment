from desa_obs import case, observe
import xarray as xr

cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})
x = xr.DataArray([1, 1], dims='x', attrs={'attr': 'x'})
y = xr.DataArray([0, 0], dims='x', attrs={'attr': 'y'})

def run(other):
    result = xr.where(cond, x, other, keep_attrs=True)
    return {'dims': list(result.dims), 'values': result.values.tolist(), 'attrs': dict(result.attrs)}

case('all_dataarrays', lambda: run(y))
case('scalar_y', lambda: run(0))
