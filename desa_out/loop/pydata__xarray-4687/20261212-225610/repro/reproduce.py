"""Reproduce: xr.where does not preserve attributes.

Issue: "xr.where not preserving attributes" / "xarray.where() drops attributes"

    da = xr.DataArray(1)
    da.attrs['foo'] = 'bar'
    xr.where(da == 0, -1, da).attrs   # shows: {}  (expected {'foo': 'bar'})
"""
import numpy as np
import xarray as xr

print("xarray version:", xr.__version__)

# --- Scenario 1: the small MCVE from the issue -------------------------------
da = xr.DataArray(1)
da.attrs["foo"] = "bar"
result = xr.where(da == 0, -1, da)
print("scenario 1: input attrs  =", da.attrs)
print("scenario 1: result attrs =", result.attrs)

# --- Scenario 2: the larger MCVE from the issue ------------------------------
data = xr.DataArray(np.ones([10, 10], dtype=np.int8))
data.attrs["attr_1"] = "test1"
data.attrs["attr_2"] = "test2"

data2 = xr.where(data == 1, 5, 0)
print("scenario 2: input attrs  =", data.attrs)
print("scenario 2: result attrs =", data2.attrs)
print("scenario 2: result dtype =", data2.dtype, "(input dtype was", data.dtype, ")")

# --- Scenario 3: Dataset variant --------------------------------------------
ds = xr.Dataset({"a": ("x", [1, 2, 3])})
ds.attrs["ds_attr"] = "keepme"
ds["a"].attrs["a_attr"] = "keepme_too"
ds2 = xr.where(ds["a"] > 1, ds, -1)
print("scenario 3: xr.where on Dataset -> attrs =", ds2.attrs)

# --- Check the reported problem ---------------------------------------------
problems = []
if result.attrs != {"foo": "bar"}:
    problems.append(
        "xr.where(da==0, -1, da).attrs is %r, expected {'foo': 'bar'}"
        % (result.attrs,)
    )
if data2.attrs != {"attr_1": "test1", "attr_2": "test2"}:
    problems.append(
        "xr.where(data==1, 5, 0).attrs is %r, expected "
        "{'attr_1': 'test1', 'attr_2': 'test2'}" % (data2.attrs,)
    )

if problems:
    for p in problems:
        print("PROBLEM:", p)
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
