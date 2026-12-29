"""이미지 처리(PNG/BMP 디코드, 확대, OCR 전 준비) 테스트."""

import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import imaging


def sample_image(w=6, h=4):
    rgb = bytes((i * 37 + 11) % 256 for i in range(w * h * 3))
    return imaging.PixelImage(w, h, rgb)


def make_bmp24(w, h, top_down=False):
    row_stride = ((w * 3 + 3) // 4) * 4
    pixels = bytearray()
    rows = range(h) if top_down else range(h - 1, -1, -1)
    for y in rows:
        row = bytearray()
        for x in range(w):
            r, g, b = (x * 20) % 256, (y * 30) % 256, 90
            row += bytes((b, g, r))
        row += b"\x00" * (row_stride - len(row))
        pixels += row
    header = b"BM" + struct.pack("<IHHI", 54 + len(pixels), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, w, -h if top_down else h, 1, 24, 0,
                       len(pixels), 0, 0, 0, 0)
    return header + info + bytes(pixels)


class PngTest(unittest.TestCase):
    def test_png_roundtrip(self):
        img = sample_image()
        decoded = imaging.decode_png(img.to_png())
        self.assertEqual((decoded.width, decoded.height), (img.width, img.height))
        self.assertEqual(decoded.rgb, img.rgb)

    def test_decode_png_bytes_rejects_garbage(self):
        with self.assertRaises(imaging.ImageError):
            imaging.decode_png_bytes(b"not a png")

    def test_ppm_roundtrip(self):
        img = sample_image(3, 2)
        decoded = imaging.decode_ppm(img.to_ppm())
        self.assertEqual(decoded.rgb, img.rgb)

    def test_load_and_save_file(self):
        img = sample_image()
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.png")
            img.save_png(p)
            loaded = imaging.load_image_file(p)
            self.assertEqual(loaded.rgb, img.rgb)


class BmpTest(unittest.TestCase):
    def test_decode_bmp_bottom_up(self):
        bmp = make_bmp24(4, 3)
        img = imaging.decode_bmp(bmp)
        self.assertEqual((img.width, img.height), (4, 3))
        # 왼쪽 위 픽셀 = (x=0,y=0) -> R=0,G=0,B=90
        self.assertEqual(tuple(img.rgb[:3]), (0, 0, 90))
        # 왼쪽 아래 픽셀 = (x=0,y=2) -> R=0,G=60,B=90
        bottom_left = (2 * 4) * 3
        self.assertEqual(tuple(img.rgb[bottom_left:bottom_left + 3]), (0, 60, 90))

    def test_decode_bmp_top_down(self):
        img = imaging.decode_bmp(make_bmp24(4, 3, top_down=True))
        self.assertEqual(tuple(img.rgb[:3]), (0, 0, 90))

    def test_bad_bmp(self):
        with self.assertRaises(imaging.ImageError):
            imaging.decode_bmp(b"BM" + b"\x00" * 10)


class UpscaleTest(unittest.TestCase):
    def test_upscale_factor_two(self):
        img = sample_image(8, 6)
        big = imaging.upscale(img, 2.0)
        self.assertEqual((big.width, big.height), (16, 12))
        self.assertEqual(len(big.rgb), 16 * 12 * 3)

    def test_upscale_noop_for_factor_one(self):
        img = sample_image()
        self.assertIs(imaging.upscale(img, 1.0), img)

    def test_upscale_respects_max_pixels(self):
        img = sample_image(20, 20)
        big = imaging.upscale(img, 10.0, max_pixels=1600)
        self.assertLessEqual(big.width * big.height, 1600)

    def test_prepare_for_ocr_expands_small_window(self):
        small = sample_image(400, 300)
        prepared = imaging.prepare_for_ocr(small)
        self.assertIsNot(prepared, small)
        self.assertGreaterEqual(prepared.width, 1100)
        self.assertGreaterEqual(prepared.height, 620)
        ratio = prepared.width / float(small.width)
        self.assertGreaterEqual(ratio, 2.0)

    def test_prepare_for_ocr_keeps_large_window(self):
        large = sample_image(1280, 720)
        self.assertIs(imaging.prepare_for_ocr(large), large)
        phone = sample_image(1080, 2400)
        self.assertIs(imaging.prepare_for_ocr(phone), phone)

    def test_crop_and_scaled_to_fit(self):
        img = sample_image(10, 8)
        cropped = img.crop(2, 2, 6, 6)
        self.assertEqual((cropped.width, cropped.height), (4, 4))
        preview, scale = img.scaled_to_fit(5, 5)
        self.assertLessEqual(preview.width, 5)
        self.assertLessEqual(preview.height, 5)
        self.assertLess(scale, 1.0)


if __name__ == "__main__":
    unittest.main()
