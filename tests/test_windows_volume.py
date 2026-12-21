import ctypes
import io
from types import SimpleNamespace

import pytest

import recovery.windows_volume as windows_volume
import recovery.carving as carving
import security.safe_io as safe_io


class FakeFunction:
    def __init__(self, callback):
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


class FakeKernel32:
    def __init__(self, data: bytes = b"") -> None:
        self.data = data
        self.position = 0
        self.closed = False
        self.open_args = None
        self.CreateFileW = FakeFunction(self.create_file)
        self.CloseHandle = FakeFunction(self.close_handle)
        self.SetFilePointerEx = FakeFunction(self.set_file_pointer)
        self.ReadFile = FakeFunction(self.read_file)
        self.DeviceIoControl = FakeFunction(self.device_io_control)

    def create_file(self, *args):
        self.open_args = args
        return 123

    def close_handle(self, _handle):
        self.closed = True
        return 1

    def set_file_pointer(self, _handle, offset, position_out, _origin):
        self.position = offset.value
        ctypes.cast(position_out, ctypes.POINTER(ctypes.c_longlong)).contents.value = self.position
        return 1

    def read_file(self, _handle, buffer, size, bytes_read_out, _overlapped):
        chunk = self.data[self.position : self.position + size]
        ctypes.memmove(buffer, chunk, len(chunk))
        ctypes.cast(
            bytes_read_out, ctypes.POINTER(windows_volume.wintypes.DWORD)
        ).contents.value = len(chunk)
        self.position += len(chunk)
        return 1

    def device_io_control(
        self,
        _handle,
        _control_code,
        _input,
        _input_size,
        output,
        output_size,
        bytes_returned_out,
        _overlapped,
    ):
        header = ctypes.cast(
            output, ctypes.POINTER(windows_volume._VolumeDiskExtents)
        ).contents
        header.number_of_disk_extents = 2
        first_extent = windows_volume._VolumeDiskExtents.extents.offset
        for index, disk_number in enumerate((2, 5)):
            extent = ctypes.cast(
                ctypes.byref(
                    output,
                    first_extent + index * ctypes.sizeof(windows_volume._DiskExtent),
                ),
                ctypes.POINTER(windows_volume._DiskExtent),
            ).contents
            extent.disk_number = disk_number
        required = first_extent + 2 * ctypes.sizeof(windows_volume._DiskExtent)
        if output_size < required:
            return 0
        ctypes.cast(
            bytes_returned_out,
            ctypes.POINTER(windows_volume.wintypes.DWORD),
        ).contents.value = required
        return 1


def use_fake_kernel(monkeypatch, kernel: FakeKernel32) -> None:
    monkeypatch.setattr(windows_volume, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(windows_volume, "_kernel32", lambda: kernel)


def test_drive_device_paths_are_recognized() -> None:
    assert windows_volume.is_windows_volume_device_path("\\\\.\\E:")
    assert not windows_volume.is_windows_volume_device_path("\\\\.\\PhysicalDrive0")
    assert not windows_volume.is_windows_volume_device_path("E:\\")


def test_raw_volume_reader_seeks_and_reads_using_read_only_access(monkeypatch) -> None:
    kernel = FakeKernel32(b"0123456789")
    use_fake_kernel(monkeypatch, kernel)

    with windows_volume.WindowsVolumeReader("\\\\.\\E:") as reader:
        assert reader.seek(3) == 3
        assert reader.read(4) == b"3456"

    assert kernel.open_args[1] == windows_volume.GENERIC_READ
    assert kernel.open_args[2] == (
        windows_volume.FILE_SHARE_READ | windows_volume.FILE_SHARE_WRITE
    )
    assert kernel.closed


def test_volume_disk_extents_are_returned(monkeypatch) -> None:
    kernel = FakeKernel32()
    use_fake_kernel(monkeypatch, kernel)

    assert windows_volume.windows_volume_disk_numbers("\\\\.\\E:") == frozenset({2, 5})
    assert kernel.closed


def test_volume_scan_saves_only_selected_candidate_bytes(monkeypatch, tmp_path) -> None:
    device_path = "\\\\.\\E:"
    image = b"prefix" + b"\xff\xd8\xffJPEG\xff\xd9" + b"suffix"
    monkeypatch.setattr(
        carving, "is_windows_volume_device_path", lambda source: source == device_path
    )
    monkeypatch.setattr(carving, "windows_volume_size", lambda _source: len(image))
    monkeypatch.setattr(carving, "open_recovery_source", lambda _source: io.BytesIO(image))

    candidates = list(
        carving.RecoveryEngine(chunk_size=8, overlap_size=4).scan(device_path, "Photos")
    )
    assert len(candidates) == 1
    assert candidates[0].source_path == device_path
    output = carving.RecoveryEngine.save_candidate(candidates[0], str(tmp_path))

    assert output.read_bytes() == b"\xff\xd8\xffJPEG\xff\xd9"
    assert image.startswith(b"prefix")


def test_raw_volume_save_requires_a_different_physical_disk(monkeypatch) -> None:
    monkeypatch.setattr(
        safe_io,
        "windows_disk_numbers_for_path",
        lambda path: frozenset({2}) if path == "\\\\.\\E:" else frozenset({2}),
    )
    with pytest.raises(ValueError, match="different physical drive"):
        safe_io.validate_source_destination("\\\\.\\E:", "F:\\Recovered")

    monkeypatch.setattr(
        safe_io,
        "windows_disk_numbers_for_path",
        lambda path: frozenset({2}) if path == "\\\\.\\E:" else frozenset({5}),
    )
    safe_io.validate_source_destination("\\\\.\\E:", "F:\\Recovered")


def test_raw_volume_save_fails_closed_when_disk_identity_is_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(
        safe_io,
        "windows_disk_numbers_for_path",
        lambda path: frozenset({2}) if path == "\\\\.\\E:" else frozenset(),
    )
    with pytest.raises(ValueError, match="could not verify the physical drive"):
        safe_io.validate_source_destination("\\\\.\\E:", "F:\\Recovered")
