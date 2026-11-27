"""Return freed memory to the operating system after large jobs.

Python and glibc keep freed memory for reuse, so after indexing a big document the process
can stay at its peak size. On a 512 MB host that matters; malloc_trim hands it back.
"""

import contextlib
import ctypes
import gc


def release_memory() -> None:
    gc.collect()
    # Not glibc (Windows, macOS, Alpine): nothing to do.
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL("libc.so.6").malloc_trim(0)
