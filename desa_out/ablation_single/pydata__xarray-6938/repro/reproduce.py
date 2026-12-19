"""Reproduce: Dataset.swap_dims() can modify the original object.

Issue: after building ``ds2`` (a Dataset whose data variable ``lev`` is 1D along
dimension ``z``), calling ``ds2.swap_dims(z="lev")`` mutates ``ds2`` itself:
``ds2["lev"].dims`` becomes ``("lev",)`` even though ``ds2.dims`` still says
``{"z": 11}``.
"""

import numpy as np
import xarray as xr

nz = 11
ds = xr.Dataset(
    data_vars={
        "y": ("z", np.linspace(0.0, 1.0, nz)),
        "lev": ("z", np.arange(nz) * 10),
    },
)
print(f"ds\n{ds}")

ds2 = (
    ds.swap_dims(z="lev")
    .rename_dims(lev="z")
    .reset_index("lev")
    .reset_coords()
)
print(f"\nds2\n{ds2}")

# Snapshot the original object before calling swap_dims on it.
before_lev_dims = ds2["lev"].dims
before_lev_var_dims = ds2.variables["lev"].dims
before_ds_dims = dict(ds2.dims)
print(f"\nds2['lev'].dims before swap_dims: {before_lev_dims}")
print(f"ds2.variables['lev'].dims before swap_dims: {before_lev_var_dims}")
print(f"ds2.dims before swap_dims: {before_ds_dims}")

swapped = ds2.swap_dims(z="lev")
print(f"\nds2, 'lev' -> dim coord\n{swapped}")

after_lev_dims = ds2["lev"].dims
after_lev_var_dims = ds2.variables["lev"].dims
after_ds_dims = dict(ds2.dims)
print(f"\nds2 after .swap_dims() applied\n{ds2}")
print(f"\nds2['lev'].dims after swap_dims: {after_lev_dims}")
print(f"ds2.variables['lev'].dims after swap_dims: {after_lev_var_dims}")
print(f"ds2.dims after swap_dims: {after_ds_dims}")

# The returned object should be the swapped one; the original must be untouched.
assert dict(swapped.dims) == {"lev": nz}, dict(swapped.dims)

if (
    after_lev_dims != before_lev_dims
    or after_lev_var_dims != before_lev_var_dims
    or after_ds_dims != before_ds_dims
):
    print(
        "\nBUG: the original Dataset was modified by .swap_dims(): "
        f"ds2['lev'].dims changed from {before_lev_dims} to {after_lev_dims} "
        f"while ds2.dims stayed {after_ds_dims}"
    )
    print("BUG_REPRODUCED")
else:
    print("\nThe original Dataset was not modified.")
    print("BUG_NOT_REPRODUCED")
