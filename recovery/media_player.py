from __future__ import annotations

import threading
import time
import tkinter as tk
from collections.abc import Callable
from queue import Empty, Full, Queue
from typing import Protocol

from PIL import Image

from recovery.preview import PreviewSource


FrameCallback = Callable[[Image.Image], None]
StatusCallback = Callable[[str], None]


class MediaPlaybackError(RuntimeError):
    pass


class AudioOutput(Protocol):
    @property
    def active(self) -> bool: ...

    def start(self) -> None: ...

    def write(self, data: object) -> object: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


class TkScheduler(Protocol):
    def after(self, ms: int, func: Callable[[], None], /) -> object: ...


class MediaPlayer:
    def __init__(
        self,
        root: TkScheduler,
        source: PreviewSource,
        on_frame: FrameCallback,
        on_status: StatusCallback,
    ) -> None:
        self.root = root
        self.source = source
        self.on_frame = on_frame
        self.on_status = on_status
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._frames: Queue[tuple[float, Image.Image]] = Queue(maxsize=3)
        self._pending_status: str | None = None
        self._status_lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_event.clear()
        while True:
            try:
                self._frames.get_nowait()
            except Empty:
                break
        with self._status_lock:
            self._pending_status = None
        self._thread = threading.Thread(target=self._play, daemon=True)
        self._thread.start()
        self._schedule_poll(0)

    def stop(self) -> None:
        self._stop_event.set()

    def _play(self) -> None:
        try:
            import av
            from av.error import FFmpegError
            import numpy as np
        except (ImportError, OSError) as error:
            with self._status_lock:
                self._pending_status = f"Playback failed to load a media dependency: {error}"
            return

        audio_output: AudioOutput | None = None
        audio_error_type: type[Exception] | None = None
        portaudio_error_type: type[Exception] = RuntimeError
        status = "Playback stopped."
        try:
            with self.source.open() as media_file:
                container = av.open(media_file, mode="r")
                try:
                    video_stream = next(iter(container.streams.video), None)
                    audio_stream = next(iter(container.streams.audio), None)
                    if video_stream is None and audio_stream is None:
                        raise ValueError("No audio or video streams were found.")
                    streams = [stream for stream in (video_stream, audio_stream) if stream is not None]
                    if audio_stream is not None:
                        import sounddevice as sd

                        portaudio_error_type: type[Exception] = sd.PortAudioError
                        audio_error_type = portaudio_error_type
                        audio_output = sd.OutputStream(
                            samplerate=48_000,
                            channels=2,
                            dtype="int16",
                            latency="high",
                        )
                        self._run_audio_operation(
                            audio_output.start, portaudio_error_type, "start"
                        )
                        resampler = av.AudioResampler(
                            format="s16", layout="stereo", rate=48_000
                        )
                    else:
                        resampler = None

                    first_timestamp: float | None = None
                    playback_start: float | None = None
                    for packet in container.demux(*streams):
                        if self._stop_event.is_set():
                            break
                        for frame in packet.decode():
                            if self._stop_event.is_set():
                                break
                            if packet.stream is None:
                                continue
                            timestamp = self._frame_timestamp(frame)
                            if first_timestamp is None:
                                first_timestamp = timestamp
                                playback_start = time.monotonic() + 0.1

                            if packet.stream.type == "video" and isinstance(frame, av.VideoFrame):
                                if frame.width * frame.height > 100_000_000:
                                    raise ValueError("This video frame is too large to display safely.")
                                image = frame.to_image()
                                image.thumbnail((900, 480), Image.Resampling.LANCZOS)
                                if playback_start is None:
                                    raise ValueError("The media playback clock could not be initialized.")
                                deadline = playback_start + max(0.0, timestamp - first_timestamp)
                                if audio_stream is None:
                                    if self._stop_event.wait(
                                        max(0.0, deadline - time.monotonic())
                                    ):
                                        break
                                self._queue_frame(deadline, image)
                            elif (
                                packet.stream.type == "audio"
                                and isinstance(frame, av.AudioFrame)
                                and resampler is not None
                            ):
                                if playback_start is not None:
                                    wait = playback_start - time.monotonic()
                                    if wait > 0 and self._stop_event.wait(wait):
                                        break
                                for output_frame in resampler.resample(frame):
                                    samples = np.asarray(
                                        output_frame.to_ndarray(), dtype=np.int16
                                    ).reshape(-1, 2)
                                    if self._stop_event.is_set():
                                        break
                                    if audio_output is not None and samples.size:
                                        self._run_audio_operation(
                                            lambda: audio_output.write(samples),
                                            portaudio_error_type,
                                            "write",
                                        )
                    if (
                        resampler is not None
                        and audio_output is not None
                        and not self._stop_event.is_set()
                    ):
                        for output_frame in resampler.resample(None):
                            samples = np.asarray(
                                output_frame.to_ndarray(), dtype=np.int16
                            ).reshape(-1, 2)
                            if self._stop_event.is_set():
                                break
                            if samples.size:
                                self._run_audio_operation(
                                    lambda: audio_output.write(samples),
                                    portaudio_error_type,
                                    "write",
                                )
                finally:
                    container.close()
        except (
            FFmpegError,
            ImportError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as error:
            status = f"Playback failed: {error}"
        else:
            status = "Playback stopped." if self._stop_event.is_set() else "Playback finished."
        finally:
            if audio_output is not None and audio_error_type is not None:
                try:
                    if audio_output.active:
                        self._run_audio_operation(
                            audio_output.stop, audio_error_type, "stop"
                        )
                except MediaPlaybackError as error:
                    status = f"{status} Audio output could not stop cleanly: {error}"
                finally:
                    try:
                        self._run_audio_operation(
                            audio_output.close, audio_error_type, "close"
                        )
                    except MediaPlaybackError as error:
                        status = f"{status} Audio output could not close cleanly: {error}"
            with self._status_lock:
                self._pending_status = status

    @staticmethod
    def _frame_timestamp(frame: object) -> float:
        pts = getattr(frame, "pts", None)
        time_base = getattr(frame, "time_base", None)
        if pts is not None and time_base is not None:
            return float(pts * time_base)
        timestamp = getattr(frame, "time", None)
        return float(timestamp) if timestamp is not None else 0.0

    def _queue_frame(self, deadline: float, image: Image.Image) -> None:
        while not self._stop_event.is_set():
            try:
                self._frames.put_nowait((deadline, image))
                return
            except Full:
                try:
                    self._frames.get_nowait()
                except Empty:
                    continue

    @staticmethod
    def _run_audio_operation(
        operation: Callable[[], object],
        error_type: type[Exception],
        action: str,
    ) -> None:
        try:
            operation()
        except error_type as error:
            raise MediaPlaybackError(f"Audio output {action} failed: {error}") from error

    def _schedule_poll(self, delay_ms: int) -> None:
        try:
            self.root.after(delay_ms, self._poll_frames)
        except tk.TclError:
            self.stop()

    def _poll_frames(self) -> None:
        now = time.monotonic()
        latest_frame: Image.Image | None = None
        next_delay_ms = 16
        while True:
            try:
                deadline, image = self._frames.get_nowait()
            except Empty:
                break
            if deadline > now:
                self._frames.put_nowait((deadline, image))
                next_delay_ms = max(1, min(16, int((deadline - now) * 1000)))
                break
            latest_frame = image
        if latest_frame is not None:
            self.on_frame(latest_frame)
        if self.is_running or not self._frames.empty():
            self._schedule_poll(next_delay_ms)
            return
        with self._status_lock:
            status = self._pending_status
            self._pending_status = None
        if status is not None:
            self.on_status(status)
