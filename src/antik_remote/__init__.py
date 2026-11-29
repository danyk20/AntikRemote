"""ANTIK Remote: channel discovery, browser control and voice control."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("antik-remote")
except PackageNotFoundError:
    __version__ = "0+unknown"
