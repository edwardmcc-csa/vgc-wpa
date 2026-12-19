"""Windows Media Foundation source reader. Decode only the NV12 luma plane."""

import ctypes as c
import os
import uuid
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager

P = c.c_void_p
U = c.c_uint32
ref = c.byref


def guid(value):
    return c.create_string_buffer(uuid.UUID(value).bytes_le)


def check(hr):
    if hr < 0:
        raise OSError(f"Windows media error {hr & 0xFFFFFFFF:#x}. Check video codec.")


def invoke(obj, slot, *args):
    if os.name != "nt":
        raise OSError("Windows is required")
    # IUnknown vtable slots. Scalars are passed explicitly, other args by pointer.
    address = c.cast(obj, c.POINTER(c.POINTER(P)))[0][slot]
    types = [type(x) if isinstance(x, (U, P)) else P for x in args]
    method = c.WINFUNCTYPE(c.c_long, P, *types)(address)
    result = method(obj, *args)
    if slot != 2:
        check(result)


def crop_size(width, height):
    if not 180 <= height < width <= 8192 or width > 4 * height:
        raise ValueError("Use a landscape video between 180p and 8K, up to 4:1")
    return (0, height * 58 // 100, width, height)


@contextmanager
def reader(path) -> Iterator[tuple[c.c_void_p, c.c_uint32]]:
    if os.name != "nt":
        raise OSError("Windows is required")
    with ExitStack() as stack:
        check(c.windll.ole32.CoInitializeEx(None, 0))
        stack.callback(c.windll.ole32.CoUninitialize)
        mf = c.windll.mfplat
        check(mf.MFStartup(0x20070, 0))
        stack.callback(mf.MFShutdown)
        source = P()
        check(
            c.windll.mfreadwrite.MFCreateSourceReaderFromURL(
                str(path), None, ref(source)
            )
        )
        stack.callback(invoke, source, 2)
        video = U(0xFFFFFFFC)
        invoke(source, 4, U(0xFFFFFFFE), U(0))
        invoke(source, 4, video, U(1))
        media = P()
        check(mf.MFCreateMediaType(ref(media)))
        stack.callback(invoke, media, 2)
        # IMFAttributes.SetGUID: video major type and NV12 subtype.
        invoke(
            media,
            24,
            guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f"),
            guid("73646976-0000-0010-8000-00aa00389b71"),
        )
        invoke(
            media,
            24,
            guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5"),
            guid("3231564e-0000-0010-8000-00aa00389b71"),
        )
        invoke(source, 7, video, None, media)
        yield source, video


def layout(source, video):
    with ExitStack() as stack:
        actual = P()
        invoke(source, 6, video, ref(actual))
        stack.callback(invoke, actual, 2)
        size = c.c_uint64()
        invoke(actual, 8, guid("1652c33d-d6b2-4012-b834-72030849a37d"), ref(size))
        width, height = divmod(size.value, 2**32)
        bounds = crop_size(width, height)
        stride = U()
        try:
            invoke(actual, 7, guid("644b4e48-1e02-4516-b0eb-c01ca9d49ac6"), ref(stride))
        except OSError:
            stride = U(width)
        return bounds, stride.value


def image(sample, bounds, stride):
    from PIL import Image

    _, top, width, height = bounds
    with ExitStack() as stack:
        buffer = P()
        invoke(sample, 41, ref(buffer))  # ConvertToContiguousBuffer
        stack.callback(invoke, buffer, 2)
        pointer, length = P(), U()
        invoke(buffer, 3, ref(pointer), None, ref(length))
        stack.callback(invoke, buffer, 4)
        if stride < width or stride * height > length.value or not pointer.value:
            raise ValueError("Unexpected video buffer layout")
        pixels = c.string_at(pointer.value + top * stride, (height - top) * stride)
        frame = Image.frombytes("L", (width, height - top), pixels, "raw", "L", stride)
        return frame.resize((1280, round((height - top) * 1280 / width)))


def frames(path, *, full=False):
    """First available sample at each half-second boundary, with actual time."""
    next_ms = 0
    with reader(path) as (source, video):
        bounds, stride = layout(source, video)
        while True:
            flags, stream, stamp, sample = U(), U(), c.c_longlong(), P()
            invoke(
                source, 9, video, U(0), ref(stream), ref(flags), ref(stamp), ref(sample)
            )
            try:
                if flags.value & 0x20:
                    bounds, stride = layout(source, video)
                if flags.value & 1:
                    raise ValueError("Video failed or changed format during playback")
                if flags.value & 2:
                    break
                ms = stamp.value // 10000
                if sample and ms >= next_ms:
                    crop = (0, 0, *bounds[2:]) if full else bounds
                    yield ms, image(sample, crop, stride)
                    next_ms = (ms // 500 + 1) * 500
            finally:
                if sample:
                    invoke(sample, 2)
