from desa_obs import case, observe
import numpy as np
import xarray as xr

def run():
    array = xr.DataArray(np.arange(6), dims='x')
    coord = xr.DataArray(np.arange(10, 16), dims='x').chunk({'x': 4})
    array = array.assign_coords(aux=coord)
    return dict(array.chunksizes.items()) == {'x': (4, 2)}

case('coordinate_chunks_match', lambda: run())
