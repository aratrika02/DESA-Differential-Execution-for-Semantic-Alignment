from desa_obs import case, observe
import xarray as xr

x = xr.DataArray([1, 1], dims='x', attrs={'attr': 'x'})
y = xr.DataArray([0, 0], dims='x', attrs={'attr': 'y'})

def run(other):
    result = xr.where(True, x, other, keep_attrs=True)
    return {'values': result.values.tolist(), 'attrs': dict(result.attrs)}

case('scalar_condition_scalar_y', lambda: run(0))
case('scalar_condition_array_y', lambda: run(y))
