"""Local file validation shared by the arena and scenario catalogs."""

from pathlib import Path
import re
from xml.etree import ElementTree as ET

from .errors import InvalidRecordError

IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*\Z")


def read_local(path: Path, directory: Path) -> tuple[Path, bytes]:
    """Read a local file contained in the given directory, including after symlink resolution."""
    path = path.resolve()
    if not path.is_relative_to(directory.resolve()):
        raise InvalidRecordError(f"Path escapes its permitted directory: {path}")
    try:
        return path, path.read_bytes()
    except OSError as error:
        raise InvalidRecordError(f"Local file unavailable: {path}") from error


def parse_xml(data: bytes, path: Path) -> ET.Element:
    """Parse XML and identify the source of malformed data."""
    try:
        return ET.fromstring(data)
    except ET.ParseError as error:
        raise InvalidRecordError(f"Invalid SDF XML: {path}") from error
