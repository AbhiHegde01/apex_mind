import os

# Keep numpy/OpenBLAS single-threaded: avoids "Memory allocation failed" on low-RAM laptops and sandboxes.
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
