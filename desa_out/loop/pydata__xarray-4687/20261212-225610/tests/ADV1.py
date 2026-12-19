from desa_obs import case, observe
import xarray as xr

def run():
    cond = xr.Variable('x', [True, False])
    x = xr.Variable('x', [1, 2], attrs={'units': 'm'})
    result = xr.where(cond, x, 0)
    observe('var_values', {'type': type(result).__name__, 'dims': list(result.dims), 'values': result.values.tolist()})
    return dict(result.attrs)

case('var_attrs', lambda: run())
