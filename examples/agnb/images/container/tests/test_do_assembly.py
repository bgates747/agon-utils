"""Independent format checks for the AGNB container writer."""

import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path

from PIL import Image


SCRIPT_FILE = Path(__file__).resolve().parents[1] / "scripts" / "do_assembly.py"
CONTAINER_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("container_do_assembly", SCRIPT_FILE)
WRITER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WRITER)
VIEWER_SPEC = importlib.util.spec_from_file_location(
    "container_viewer", SCRIPT_FILE.with_name("view_agnb.py")
)
VIEWER = importlib.util.module_from_spec(VIEWER_SPEC)
VIEWER_SPEC.loader.exec_module(VIEWER)


def read_chunk(data: bytes, offset: int, boundary: int):
    if offset + 8 > boundary:
        raise AssertionError(f"truncated chunk header at {offset}")
    chunk_id = data[offset : offset + 4]
    payload_size = struct.unpack_from("<I", data, offset + 4)[0]
    payload_start = offset + 8
    payload_end = payload_start + payload_size
    next_offset = payload_start + ((payload_size + 3) & ~3)
    if payload_end > boundary or next_offset > boundary:
        raise AssertionError(f"chunk {chunk_id!r} crosses its boundary")
    if any(data[payload_end:next_offset]):
        raise AssertionError(f"chunk {chunk_id!r} has nonzero padding")
    return chunk_id, payload_start, payload_end, next_offset


class ContainerWriterTests(unittest.TestCase):
    def test_images_include_contains_application_metadata_without_filenames(self):
        records = WRITER.load_image_records()
        with tempfile.TemporaryDirectory() as temporary_directory:
            original_output = WRITER.ASM_IMAGES_FILE
            try:
                WRITER.ASM_IMAGES_FILE = Path(temporary_directory) / "images.inc"
                WRITER.write_images_include(records)
                generated = WRITER.ASM_IMAGES_FILE.read_text()
            finally:
                WRITER.ASM_IMAGES_FILE = original_output

        first = records[0]
        self.assertIn("image_width: equ image_type+3", generated)
        self.assertIn("image_height: equ image_width+3", generated)
        self.assertIn("image_filesize: equ image_height+3", generated)
        self.assertIn("image_ex_filename: equ image_filesize+3", generated)
        self.assertIn("image_record_size: equ image_ex_filename+3", generated)
        self.assertIn(f"buf_{first.name}: equ {first.bufferId}", generated)
        self.assertIn("image_bufferIds:", generated)
        self.assertIn(f"\tdw {first.bufferId}\n", generated)
        self.assertIn(
            f"\tdl 1, {first.width}, {first.height}, {first.dataSize}, "
            "0xFFFFFF\n",
            generated,
        )
        self.assertNotIn("image_filename", generated)
        self.assertNotIn("fn_", generated)
        self.assertNotIn(".rgba2", generated)

    def test_full_container_matches_shared_assets(self):
        records = WRITER.load_image_records()
        container = WRITER.build_container(records)

        self.assertEqual(container[:4], b"RIFF")
        self.assertEqual(struct.unpack_from("<I", container, 4)[0], len(container) - 8)
        self.assertEqual(container[8:12], b"AGNB")

        offset = 12
        chunk_id, start, end, offset = read_chunk(container, offset, len(container))
        self.assertEqual(chunk_id, b"VERS")
        self.assertEqual(container[start:end], b"\x00\x01")

        record_index = 0
        while offset < len(container):
            chunk_id, list_start, list_end, offset = read_chunk(
                container, offset, len(container)
            )
            self.assertEqual(chunk_id, b"LIST")
            self.assertEqual(container[list_start : list_start + 4], b"BUFR")

            nested_offset = list_start + 4
            nested = []
            while nested_offset < list_end:
                item = read_chunk(container, nested_offset, list_end)
                nested.append(item)
                nested_offset = item[3]
            self.assertEqual(nested_offset, list_end)
            self.assertEqual([item[0] for item in nested], [b"BHDR", b"IMAG", b"DATA"])

            record = records[record_index]
            _id, payload_start, payload_end, _next = nested[0]
            self.assertEqual(payload_end - payload_start, 2)
            self.assertEqual(
                struct.unpack_from("<H", container, payload_start)[0],
                record.bufferId,
            )

            _id, payload_start, payload_end, _next = nested[1]
            self.assertEqual(payload_end - payload_start, 5)
            width, height, image_format = struct.unpack_from(
                "<HHB", container, payload_start
            )
            self.assertEqual((width, height, image_format), (record.width, record.height, 1))

            _id, payload_start, payload_end, _next = nested[2]
            self.assertEqual(payload_end - payload_start, record.width * record.height)
            self.assertEqual(container[payload_start:payload_end], record.rgbaFile.read_bytes())
            record_index += 1

        self.assertEqual(offset, len(container))
        self.assertEqual(record_index, len(records))
        self.assertEqual(len(records), 250)
        self.assertLessEqual(len(records), 256)

        for record in records:
            png_file = WRITER.SHARED_PROCESSED_DIR / f"{record.name}.png"
            with Image.open(png_file) as image:
                self.assertEqual(image.size, (record.width, record.height))


class LoaderLifecycleTests(unittest.TestCase):
    def test_each_open_resets_logical_reader_position(self):
        loader = (CONTAINER_ROOT.parents[1] / "api" / "agnb_api.inc").read_text()
        open_body = loader.split("agnb_open:", 1)[1].split("agnb_close:", 1)[0]

        self.assertIn(
            "ld (agnb_state+agnb_state_file_offset),hl",
            open_body,
        )
        self.assertIn(
            "ld (agnb_state+agnb_state_file_offset+3),a",
            open_body,
        )
        self.assertIn(
            "ld (agnb_state+agnb_state_bytes_read),hl",
            open_body,
        )
        self.assertIn(
            "ld (agnb_state+agnb_state_bytes_read+3),a",
            open_body,
        )

    def test_runtime_harness_traverses_container_twice(self):
        app = (CONTAINER_ROOT / "src" / "asm" / "app.asm").read_text()
        main_body = app.split("main:", 1)[1].split("mainloop:", 1)[0]
        self.assertEqual(main_body.count("call agnb_load_images"), 2)


class AlignedImageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.container = self.directory / "test.agnb"

    def image(self, buffer_id, size):
        pixels = bytes(i % 256 for i in range(size))
        path = self.directory / f"{buffer_id}.rgba2"
        path.write_bytes(pixels)
        return WRITER.ImageRecord("test.png", "test", buffer_id, size, 1, path, size)

    def read(self, data):
        self.container.write_bytes(data)
        return VIEWER.parse_container(self.container)[1]

    def test_alignment_is_per_record_and_handles_small_gaps(self):
        last = self.image(2, 257)
        for first_size, offset, junk_size in (
            (384, 512, 0), (388, 1024, 508), (392, 512, None)
        ):
            with self.subTest(first_size=first_size):
                first = self.image(1, first_size)
                records = [first, last]
                old = WRITER.build_container(records)
                new = WRITER.build_container(records, align_buffer_ids={2})
                self.assertEqual(old[20:22], b"\x00\x01")
                self.assertEqual(new[20:22], b"\x00\x04")
                old_first, old_last = self.read(old)
                new_first, new_last = self.read(new)
                self.assertEqual(old_last.dataOffset, 120 + first_size)
                self.assertEqual(new_first.dataOffset, old_first.dataOffset)
                self.assertEqual(new_last.dataOffset, offset)
                self.assertEqual(new[offset:offset + last.dataSize], last.rgbaFile.read_bytes())
                junk_header = old_last.dataOffset - 8
                if junk_size is None:
                    self.assertEqual(new[junk_header:junk_header + 4], b"DATA")
                else:
                    self.assertEqual(new[junk_header:junk_header + 4], b"JUNK")
                    self.assertEqual(struct.unpack_from("<I", new, junk_header + 4)[0], junk_size)

    def test_rejects_bad_alignment_chunks_and_legacy_version(self):
        good = WRITER.build_container([self.image(1, 257)], align_buffer_ids={1})
        self.assertEqual(self.read(good)[0].dataOffset, 512)

        def replace_junk(chunks):
            data = bytearray(good[:64] + chunks + good[504:])
            struct.pack_into("<I", data, 4, len(data) - 8)
            struct.pack_into("<I", data, 28, len(data) - 32)
            return data

        junk = WRITER.make_chunk(b"JUNK", bytes(432))
        fixtures = {
            "nonzero": replace_junk(WRITER.make_chunk(b"JUNK", b"x" + bytes(431))),
            "misaligned": replace_junk(WRITER.make_chunk(b"JUNK", bytes(428))),
            "oversize": replace_junk(WRITER.make_chunk(b"JUNK", bytes(944))),
            "unaligned-size": replace_junk(WRITER.make_chunk(b"JUNK", bytes(431))),
            "duplicate": replace_junk(junk + WRITER.make_chunk(b"JUNK", b"")),
            "misplaced": good[:36] + junk + good[36:64] + good[504:],
            "padding-outside-list": good[:-1],
            "truncated-junk": good[:400],
            "crosses-list-boundary": good[:68] + struct.pack("<I", len(good)) + good[72:],
            "legacy-with-junk": good[:21] + b"\x01" + good[22:],
        }
        for name in ("misplaced", "padding-outside-list", "truncated-junk"):
            data = bytearray(fixtures[name])
            struct.pack_into("<I", data, 4, len(data) - 8)
            struct.pack_into("<I", data, 28, len(data) - 32)
            fixtures[name] = data
        for name, data in fixtures.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.read(data)


if __name__ == "__main__":
    unittest.main()
