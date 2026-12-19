from desa_obs import case, observe
import xarray as xr

cond = xr.DataArray([True, False], dims='x', attrs={'attr': 'cond'})

def combine(attrs, context):
    return {'c': 1}

def run(mode):
    return dict(xr.where(cond, 1, 0, keep_attrs=mode).attrs)

case('callable_mode', lambda: run(combine))
case('override_mode', lambda: run('override'))
case('drop_mode', lambda: run('drop'))
