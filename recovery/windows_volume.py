from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from dataclasses import dataclass


logger = logging.getLogger(__name__)

DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3
GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x00000080
FILE_BEGIN = 0
IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS = 0x00560000
ERROR_MORE_DATA = 234
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _DiskExtent(ctypes.Structure):
    _fields_ = [
        ("disk_number", wintypes.DWORD),
        ("starting_offset", ctypes.c_longlong),
        ("extent_length", ctypes.c_longlong),
    ]


class _VolumeDiskExtents(ctypes.Structure):
    _fields_ = [
        ("number_of_disk_extents", wintypes.DWORD),
        ("extents", _DiskExtent * 1),
    ]


@dataclass(frozen=True)
class WindowsVolume:
    root: str
    device_path: str
    label: str
    total_bytes: int

    @property
    def display_name(self) -> str:
        return f"{self.root}  {self.label}  ({format_size(self.total_bytes)})"


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:,.0f} {unit}" if unit == "B" else f"{value:,.1f} {unit}"
        value /= 1024
    return f"{size:,} B"


def is_windows_volume_device_path(path: str) -> bool:
    return (
        len(path) == 6
        and path.startswith("\\\\.\\")
        and path[4].isalpha()
        and path[5] == ":"
    )


def list_windows_volumes() -> list[WindowsVolume]:
    if os.name != "nt":
        return []

    kernel32 = _kernel32()
    get_logical_drives = kernel32.GetLogicalDrives
    get_logical_drives.restype = wintypes.DWORD
    get_drive_type = kernel32.GetDriveTypeW
    get_drive_type.argtypes = [wintypes.LPCWSTR]
    get_drive_type.restype = wintypes.UINT

    drive_mask = get_logical_drives()
    volumes: list[WindowsVolume] = []
    for index in range(26):
        if not drive_mask & (1 << index):
            continue
        root = f"{chr(ord('A') + index)}:\\"
        if get_drive_type(root) not in {DRIVE_REMOVABLE, DRIVE_FIXED}:
            continue
        device_path = f"\\\\.\\{root[:2]}"
        try:
            total_bytes = windows_volume_size(device_path)
        except OSError as error:
            logger.warning("Skipped volume %s because its size could not be read: %s", root, error)
            continue
        volumes.append(
            WindowsVolume(
                root=root,
                device_path=device_path,
                label=_volume_label(root),
                total_bytes=total_bytes,
            )
        )
    return volumes


def windows_volume_size(device_path: str) -> int:
    root = _root_from_device_path(device_path)
    kernel32 = _kernel32()
    get_disk_free_space = kernel32.GetDiskFreeSpaceExW
    get_disk_free_space.argtypes = [
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
    ]
    get_disk_free_space.restype = wintypes.BOOL
    available = ctypes.c_ulonglong()
    total = ctypes.c_ulonglong()
    free = ctypes.c_ulonglong()
    if not get_disk_free_space(root, ctypes.byref(available), ctypes.byref(total), ctypes.byref(free)):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(total.value)


class WindowsVolumeReader:
    def __init__(self, device_path: str) -> None:
        if not is_windows_volume_device_path(device_path):
            raise ValueError("A Windows drive-letter volume path is required.")
        self._kernel32 = _kernel32()
        create_file = self._kernel32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        self._handle = create_file(
            device_path,
            GENERIC_READ,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        if self._handle == INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        self._position = 0

    def __enter__(self) -> WindowsVolumeReader:
        return self

    def __exit__(self, _exc_type: object, _exc_value: object, _traceback: object) -> None:
        self.close()

    def close(self) -> None:
        if self._handle is not None:
            close_handle = self._kernel32.CloseHandle
            close_handle.argtypes = [wintypes.HANDLE]
            close_handle.restype = wintypes.BOOL
            if not close_handle(self._handle):
                raise ctypes.WinError(ctypes.get_last_error())
            self._handle = None

    def seek(self, offset: int, whence: int = 0) -> int:
        if self._handle is None:
            raise ValueError("The volume reader is closed.")
        if whence == 0:
            target = offset
        elif whence == 1:
            target = self._position + offset
        elif whence == 2:
            target = windows_volume_size_from_handle(self._kernel32, self._handle) + offset
        else:
            raise ValueError(f"Invalid whence value: {whence}")
        if target < 0:
            raise ValueError("Cannot seek before the beginning of a volume.")

        new_position = ctypes.c_longlong()
        set_pointer = self._kernel32.SetFilePointerEx
        set_pointer.argtypes = [
            wintypes.HANDLE,
            ctypes.c_longlong,
            ctypes.POINTER(ctypes.c_longlong),
            wintypes.DWORD,
        ]
        set_pointer.restype = wintypes.BOOL
        if not set_pointer(self._handle, ctypes.c_longlong(target), ctypes.byref(new_position), FILE_BEGIN):
            raise ctypes.WinError(ctypes.get_last_error())
        self._position = int(new_position.value)
        return self._position

    def read(self, size: int = -1) -> bytes:
        if self._handle is None:
            raise ValueError("The volume reader is closed.")
        if size < 0:
            raise ValueError("Unbounded reads from a drive volume are not supported.")
        if size == 0:
            return b""

        buffer = ctypes.create_string_buffer(size)
        bytes_read = wintypes.DWORD()
        read_file = self._kernel32.ReadFile
        read_file.argtypes = [
            wintypes.HANDLE,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        read_file.restype = wintypes.BOOL
        if not read_file(self._handle, buffer, size, ctypes.byref(bytes_read), None):
            raise ctypes.WinError(ctypes.get_last_error())
        self._position += int(bytes_read.value)
        return buffer.raw[: bytes_read.value]


def windows_volume_disk_numbers(device_path: str) -> frozenset[int]:
    kernel32, handle = _open_volume_handle(device_path)
    try:
        device_io_control = kernel32.DeviceIoControl
        device_io_control.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        device_io_control.restype = wintypes.BOOL
        for buffer_size in (1024, 4096, 65536):
            buffer = ctypes.create_string_buffer(buffer_size)
            bytes_returned = wintypes.DWORD()
            if device_io_control(
                handle,
                IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS,
                None,
                0,
                buffer,
                buffer_size,
                ctypes.byref(bytes_returned),
                None,
            ):
                header = ctypes.cast(buffer, ctypes.POINTER(_VolumeDiskExtents)).contents
                first_extent = _VolumeDiskExtents.extents.offset
                required = first_extent + header.number_of_disk_extents * ctypes.sizeof(_DiskExtent)
                if required > bytes_returned.value:
                    raise OSError("Windows returned incomplete physical-drive information.")
                return frozenset(
                    ctypes.cast(
                        ctypes.byref(buffer, first_extent + index * ctypes.sizeof(_DiskExtent)),
                        ctypes.POINTER(_DiskExtent),
                    ).contents.disk_number
                    for index in range(header.number_of_disk_extents)
                )
            error = ctypes.get_last_error()
            if error != ERROR_MORE_DATA:
                raise ctypes.WinError(error)
        raise OSError("The volume has too many physical-drive extents to inspect safely.")
    finally:
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL
        if not close_handle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def windows_disk_numbers_for_path(path: str) -> frozenset[int]:
    if os.name != "nt":
        raise OSError("Physical-drive identity checks are available only on Windows.")

    if is_windows_volume_device_path(path):
        device_path = path
    else:
        kernel32 = _kernel32()
        get_volume_path = kernel32.GetVolumePathNameW
        get_volume_path.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        get_volume_path.restype = wintypes.BOOL
        root_buffer = ctypes.create_unicode_buffer(32768)
        if not get_volume_path(path, root_buffer, len(root_buffer)):
            raise ctypes.WinError(ctypes.get_last_error())
        device_path = _device_path_from_root(root_buffer.value)
    return windows_volume_disk_numbers(device_path)


def _volume_label(root: str) -> str:
    kernel32 = _kernel32()
    get_volume_information = kernel32.GetVolumeInformationW
    get_volume_information.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    get_volume_information.restype = wintypes.BOOL
    label = ctypes.create_unicode_buffer(261)
    filesystem = ctypes.create_unicode_buffer(261)
    if get_volume_information(root, label, len(label), None, None, None, filesystem, len(filesystem)):
        return label.value or "Local volume"
    return "Local volume"


def _open_volume_handle(device_path: str) -> tuple[ctypes.WinDLL, int]:
    if os.name != "nt":
        raise OSError("Raw volume access is available only on Windows.")
    if not is_windows_volume_device_path(device_path):
        raise ValueError("A Windows drive-letter volume path is required.")
    kernel32 = _kernel32()
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    handle = create_file(
        device_path,
        GENERIC_READ,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    return kernel32, handle


def _kernel32() -> ctypes.WinDLL:
    if os.name != "nt":
        raise OSError("Windows volume access is available only on Windows.")
    return ctypes.WinDLL("kernel32", use_last_error=True)


def _root_from_device_path(device_path: str) -> str:
    if not is_windows_volume_device_path(device_path):
        raise ValueError("A Windows drive-letter volume path is required.")
    return f"{device_path[4:6]}\\"


def _device_path_from_root(root: str) -> str:
    normalized = root.rstrip("\\/")
    if normalized.startswith("\\\\?\\"):
        return "\\\\.\\" + normalized[4:]
    if len(normalized) >= 2 and normalized[1] == ":":
        return "\\\\.\\" + normalized[:2]
    raise ValueError("The destination is not on a local Windows volume.")


def windows_volume_size_from_handle(kernel32: ctypes.WinDLL, handle: int) -> int:
    device_io_control = kernel32.DeviceIoControl
    device_io_control.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    device_io_control.restype = wintypes.BOOL
    length = ctypes.c_longlong()
    bytes_returned = wintypes.DWORD()
    ioctl_disk_get_length_info = 0x0007405C
    if not device_io_control(
        handle,
        ioctl_disk_get_length_info,
        None,
        0,
        ctypes.byref(length),
        ctypes.sizeof(length),
        ctypes.byref(bytes_returned),
        None,
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(length.value)
