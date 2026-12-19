from desa_obs import case, observe
import xarray as xr

def run(label, policy):
    time = xr.DataArray([0, 1], dims='time', attrs={'long_name': 'Time'})
    air = xr.DataArray([0.0, 1.0], dims='time', coords={'time': time}, attrs={'long_name': 'air'}, name='air')
    result = xr.where(True, air, air, keep_attrs=policy)
    observe(label + '_time_attrs', dict(result.time.attrs))
    observe(label + '_data_attrs', dict(result.attrs))

def relabel(attrs, context):
    return {'label': attrs[0]['long_name']}

case('override_policy', lambda: run('override', 'override'))
case('callable_policy', lambda: run('callable', relabel))
