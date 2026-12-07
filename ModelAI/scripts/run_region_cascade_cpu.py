"""Resume the localization/crop-classification experiment without concurrent copies."""
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('MKL_NUM_THREADS','4')


def main():
    import ctypes
    from ctypes import wintypes
    # A Windows named mutex is released by the OS even if the worker crashes.
    mutex=None
    if os.name=='nt':
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
        kernel.CreateMutexW.restype=wintypes.HANDLE
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        mutex=kernel.CreateMutexW(None,False,r'Local\VisionSortAI-RegionCascade-20261203')
        if not mutex:raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error()==183:
            kernel.CloseHandle(mutex)
            raise RuntimeError('The region training worker is already running')
    try:
        from trashsmart.regions.workflow import train
        folder=ROOT/'outputs/region-cascade-20261203'
        train(folder/'training-data',folder/'experiment',ROOT/'yolo11s.pt',epochs=60,threads=4)
    finally:
        if mutex:
            kernel.CloseHandle.argtypes=[wintypes.HANDLE]
            kernel.CloseHandle(mutex)


if __name__=='__main__':main()
