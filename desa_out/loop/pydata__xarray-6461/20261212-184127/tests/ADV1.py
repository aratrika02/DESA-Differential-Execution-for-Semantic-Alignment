from desa_obs import case, observe
import xarray as xr

cond = xr.Variable('i', [True, False], attrs={'attr': 'cond'})
xv = xr.Variable('i', [1, 1], attrs={'attr': 'x'})
yv = xr.Variable('i', [0, 0], attrs={'attr': 'y'})

def run(x, y):
    r = xr.where(cond, x, y, keep_attrs=True)
    return {'values': r.values.tolist(), 'attrs': dict(r.attrs)}

case('var_scalar_x_var_y', lambda: run(1, yv))
case('var_all_variables', lambda: run(xv, yv))
case('var_var_x_scalar_y', lambda: run(xv, 0))
