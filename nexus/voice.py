"""Optional low-latency voice chat using sounddevice (PortAudio)."""
from __future__ import annotations

import base64
import threading
from collections import deque

SAMPLE_RATE = 16000
BLOCK = 640  # 40 ms
BYTES_PER_FRAME = BLOCK * 2


class VoiceChat:
    def __init__(self, volume: float = 0.85):
        self.volume = float(volume)
        self.available = False
        self.running = False
        self.error = ""
        self.active = False
        self.tx_callback = None
        self._sd = None
        self._np = None
        self._in_stream = None
        self._out_stream = None
        self._rx = deque(maxlen=6)
        self._lock = threading.Lock()
        self._current = None
        self._offset = 0
        try:
            import numpy as np
            import sounddevice as sd
            self._np = np
            self._sd = sd
            # Report unavailable early when no audio devices exist.
            devices = sd.query_devices()
            if not devices:
                self.error = "No audio devices found"
            else:
                self.available = True
        except Exception as exc:
            self.error = f"Voice unavailable: {exc.__class__.__name__}"

    def start(self, tx_callback):
        self.tx_callback = tx_callback
        if not self.available or self.running:
            return self.running
        sd = self._sd
        try:
            self._in_stream = sd.InputStream(
                samplerate=SAMPLE_RATE, blocksize=BLOCK, channels=1, dtype="int16",
                callback=self._in_cb)
            self._out_stream = sd.OutputStream(
                samplerate=SAMPLE_RATE, blocksize=BLOCK, channels=1, dtype="int16",
                callback=self._out_cb)
            self._in_stream.start()
            self._out_stream.start()
            self.running = True
            self.error = ""
        except Exception as exc:
            self.error = f"Voice device error: {exc}"
            self.close_streams()
            self.running = False
            self.available = False
        return self.running

    def close_streams(self):
        for attr in ("_in_stream", "_out_stream"):
            stream = getattr(self, attr)
            if stream is not None:
                try:
                    stream.stop()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
                setattr(self, attr, None)
        self.running = False

    def close(self):
        self.close_streams()
        self.active = False
        self.tx_callback = None
        with self._lock:
            self._rx.clear()
        self._current = None

    def set_active(self, active: bool):
        self.active = bool(active)

    def set_volume(self, volume: float):
        self.volume = max(0.0, min(1.0, float(volume)))

    def _in_cb(self, indata, frames, time_info, status):
        if not self.active or self.tx_callback is None:
            return
        try:
            if frames != BLOCK:
                buf = self._np.zeros((BLOCK, 1), dtype="int16")
                n = min(frames, BLOCK)
                buf[:n] = indata[:n]
                raw = buf.tobytes()
            else:
                raw = indata.tobytes()
            payload = base64.b64encode(raw).decode("ascii")
            self.tx_callback(payload)
        except Exception:
            pass

    def _out_cb(self, outdata, frames, time_info, status):
        np = self._np
        try:
            outdata.fill(0)
            pos = 0
            while pos < frames:
                if self._current is None or self._offset >= len(self._current):
                    with self._lock:
                        if self._rx:
                            self._current = self._rx.popleft()
                        else:
                            self._current = None
                    self._offset = 0
                    if self._current is None:
                        break
                n = min(frames - pos, len(self._current) - self._offset)
                chunk = self._current[self._offset:self._offset + n]
                if self.volume != 1.0:
                    chunk = (chunk.astype(np.float32) * self.volume).astype(np.int16)
                outdata[pos:pos + n, 0] = chunk
                self._offset += n
                pos += n
        except Exception:
            outdata.fill(0)

    def feed(self, data_b64: str):
        if not self.running:
            return
        try:
            raw = base64.b64decode(data_b64, validate=True)
            if len(raw) < 64 or len(raw) > BYTES_PER_FRAME * 4:
                return
            arr = self._np.frombuffer(raw, dtype=np.int16).astype(self._np.int16)
            if len(arr) < BLOCK:
                arr = self._np.pad(arr, (0, BLOCK - len(arr)))
            elif len(arr) > BLOCK:
                arr = arr[:BLOCK]
            with self._lock:
                self._rx.append(arr.copy())
        except Exception:
            pass
