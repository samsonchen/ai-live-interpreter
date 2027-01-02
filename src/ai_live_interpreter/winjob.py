"""Windows only: cloudflared ends when this program ends, also when it crashes or its window is closed. Adapted from simple-ars."""

from __future__ import annotations

import ctypes
import sys

KILL_ON_JOB_CLOSE, EXTENDED_LIMITS = 0x2000, 9
SET_QUOTA, TERMINATE = 0x0100, 0x0001


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32), ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32)]


class _Extended(ctypes.Structure):
    _fields_ = [("Basic", _Basic), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


_job = None  # open until this process ends; Windows then closes it and ends what is in it


def end_with_us(pid: int) -> bool:
    """Put a process that we started into our job. False if that is not possible; it then only ends on a normal stop."""
    global _job
    if sys.platform != "win32":
        return False
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = wintypes.HANDLE, [ctypes.c_void_p, wintypes.LPCWSTR]
    k.OpenProcess.restype, k.OpenProcess.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    if _job is None:
        job = k.CreateJobObjectW(None, None)
        limits = _Extended()
        limits.Basic.LimitFlags = KILL_ON_JOB_CLOSE
        if not job or not k.SetInformationJobObject(job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
            return False
        _job = job
    process = k.OpenProcess(SET_QUOTA | TERMINATE, False, pid)
    if not process:
        return False
    try:
        return bool(k.AssignProcessToJobObject(_job, process))
    finally:
        k.CloseHandle(process)
