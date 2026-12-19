from desa_obs import case, observe
import xarray as xr

cond = xr.Variable('i', [True, False], attrs={'attr': 'cond'})

def run():
    result = xr.where(cond, 1, 0, keep_attrs=True)
    return {'is_variable': isinstance(result, xr.Variable), 'dims': list(result.dims), 'values': result.values.tolist(), 'attrs': dict(result.attrs)}

case('variable_condition', lambda: run())
