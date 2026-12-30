"""Writes zips with every core: zipfile compresses one file at a time, on one core.

The files are compressed at the same time and then written in order, so the same files always give the same zip. A file
that goes into several zips is compressed only once when they get the same cache.
"""
import os
import zipfile
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor


def deflate(source, level):
    """(crc, size, compressed bytes) of a file, or of bytes."""
    if isinstance(source, bytes):
        data = source
    else:
        with open(source, "rb") as f:
            data = f.read()
    packer = zlib.compressobj(level, zlib.DEFLATED, -zlib.MAX_WBITS)
    return zlib.crc32(data), len(data), packer.compress(data) + packer.flush()


def write(path, entries, level=6, date=(1980, 1, 1, 0, 0, 0), cache=None):
    """entries: [(name in the zip, the file's path or its bytes)]. cache: {} shared by the zips that hold the same files."""
    cores = os.cpu_count() or 1
    left, waiting = deque(entries), deque()
    with ThreadPoolExecutor(cores) as pool, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        while left or waiting:
            while left and len(waiting) < 2 * cores:   # not all at once: they are in memory until written
                name, source = left.popleft()
                job = cache.get(source) if cache is not None else None
                if job is None:
                    job = pool.submit(deflate, source, level)
                    if cache is not None:
                        cache[source] = job
                waiting.append((name, job))
            name, job = waiting.popleft()
            add(z, name, date, *job.result())


def add(z, name, date, crc, size, packed):
    """Adds a file that is compressed already, which zipfile has no function for."""
    info = zipfile.ZipInfo(name, date)
    info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
    info.CRC, info.file_size, info.compress_size = crc, size, len(packed)
    info.header_offset = z.fp.tell()
    z.fp.write(info.FileHeader())
    z.fp.write(packed)
    z.filelist.append(info)
    z.NameToInfo[name] = info
    z.start_dir = z.fp.tell()
    z._didModify = True
