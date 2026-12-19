from desa_obs import case, observe
import numpy as np
import xarray as xr


def run():
    ds = xr.Dataset(coords={'a': np.array([2, 7], dtype='i4'),
                            'c': np.array([-3, 4], dtype='i2')})
    stacked = ds.stack(z=('a', 'c'))
    a, c = stacked['a'].values, stacked['c'].values
    observe('a_dtype', str(a.dtype))
    observe('c_dtype', str(c.dtype))
    observe('level_labels', [a.tolist(), c.tolist()])


case('two_level_stack', lambda: run())
