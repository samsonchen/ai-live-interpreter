"""EXPERIMENT: makes speech faster without making it higher (WSOLA): leaves out pieces, and joins the rest where the waves fit."""

from __future__ import annotations

import numpy as np

HALF = 360  # samples at 24 kHz: 15 ms
SEARCH = 240


class Faster:
    def __init__(self, speed: float) -> None:
        self.speed, self.buffer, self.at = speed, np.zeros(0, np.float32), 0.0
        self.tail: np.ndarray | None = None
        self.rise = (0.5 - 0.5 * np.cos(np.pi * (np.arange(HALF) + 0.5) / HALF)).astype(np.float32)

    def feed(self, pcm: bytes, last: bool = False) -> bytes:
        self.buffer = np.concatenate([self.buffer, np.frombuffer(pcm, "<i2").astype(np.float32)])
        if last:
            self.buffer = np.concatenate([self.buffer, np.zeros(SEARCH + 2 * HALF, np.float32)])
        out = []
        while int(self.at) + SEARCH + 2 * HALF <= len(self.buffer):
            first = max(0, int(self.at) - SEARCH)
            if self.tail is None:
                best = int(self.at)
                out.append(self.buffer[best:best + HALF])
            else:
                near = np.lib.stride_tricks.sliding_window_view(self.buffer[first:int(self.at) + SEARCH + HALF], HALF)
                best = first + int(np.argmax(near @ self.tail / np.sqrt((near * near).sum(1) + 1e3)))
                out.append(self.tail * (1 - self.rise) + self.buffer[best:best + HALF] * self.rise)
            self.tail = self.buffer[best + HALF:best + 2 * HALF]
            self.at += HALF * self.speed
        done = max(0, int(self.at) - SEARCH)
        self.buffer, self.at = self.buffer[done:], self.at - done
        return np.clip(np.concatenate(out), -32768, 32767).astype("<i2").tobytes() if out else b""


class Half:
    """48 kHz to 24 kHz."""

    def __init__(self) -> None:
        at = np.arange(-31, 32)
        self.taps = np.sinc(at * 0.47) * 0.47 * np.hamming(63)
        self.buffer = np.zeros(62)

    def feed(self, pcm: bytes) -> bytes:
        self.buffer = np.concatenate([self.buffer, np.frombuffer(pcm, "<i2")])
        count = (len(self.buffer) - 62 + 1) // 2
        if count <= 0:
            return b""
        out = np.convolve(self.buffer, self.taps, "valid")[:count * 2:2]
        self.buffer = self.buffer[count * 2:]
        return np.clip(out, -32768, 32767).astype("<i2").tobytes()


def levels(pcm: bytes, step: int = 480) -> list[float]:
    """How loud each 20 ms are, in dB."""
    samples = np.frombuffer(pcm, "<i2").astype(np.float32)
    samples = samples[:len(samples) // step * step].reshape(-1, step)
    return (10 * np.log10(np.maximum((samples ** 2).mean(1), 1e-3) / 32768 ** 2)).tolist()
