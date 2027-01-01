"""The decoder must match an advertised format, whatever the file is called."""

from pathlib import Path

import pytest
from PIL import Image

from app.converters.base import UnsupportedConversionError
from app.converters.images import ImageToPdfConverter


@pytest.mark.parametrize("fmt", ["PCX", "PPM", "TGA", "ICNS"])
def test_disguised_format_is_rejected(tmp_path: Path, fmt: str) -> None:
    source = tmp_path / "photo.png"
    Image.new("RGB", (64, 64), "red").save(source, fmt)

    with pytest.raises(UnsupportedConversionError):
        ImageToPdfConverter().convert(source, tmp_path)


@pytest.mark.parametrize(
    ("name", "fmt"),
    [
        ("a.png", "PNG"),
        ("a.jpg", "JPEG"),
        ("phone.jpg", "MPO"),
        ("a.webp", "WEBP"),
        ("a.bmp", "BMP"),
        ("a.tif", "TIFF"),
        ("a.gif", "GIF"),
        ("a.heic", "HEIF"),
    ],
)
def test_advertised_formats_still_convert(tmp_path: Path, name: str, fmt: str) -> None:
    source = tmp_path / name
    Image.new("RGB", (64, 64), "red").save(source, fmt)

    result = ImageToPdfConverter().convert(source, tmp_path)

    assert result.path.read_bytes().startswith(b"%PDF")
