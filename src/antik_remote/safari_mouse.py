"""Post one macOS mouse event from an Accessibility-authorized Python app."""
import ctypes
import json
import sys
from pathlib import Path


class Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


def main():
    output = Path(sys.argv[1])
    try:
        x, y, kind = float(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])
        library = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        library.AXIsProcessTrusted.restype = ctypes.c_bool
        if not library.AXIsProcessTrusted():
            raise RuntimeError("Enable Device Control and Data Access for the Python application.")
        library.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, Point, ctypes.c_uint32]
        library.CGEventCreateMouseEvent.restype = ctypes.c_void_p
        library.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        library.CFRelease.argtypes = [ctypes.c_void_p]
        event = library.CGEventCreateMouseEvent(None, kind, Point(x, y), 0)
        if not event:
            raise RuntimeError("macOS could not create the mouse event.")
        try:
            library.CGEventPost(0, event)
        finally:
            library.CFRelease(event)
        output.write_text(json.dumps({"ok": True}))
    except Exception as exc:
        output.write_text(json.dumps({"error": str(exc)}))


if __name__ == "__main__":
    main()
