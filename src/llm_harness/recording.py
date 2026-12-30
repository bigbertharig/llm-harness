"""Silent MP4 capture of one operator-selected view."""

import secrets
import threading
import time
from contextlib import closing
from pathlib import Path


class Recording:
    def __init__(self, desktop, grant, index, first):
        from imageio_ffmpeg import write_frames

        self.grant_id = grant["id"]
        self.path = Path(grant["record_dir"]) / (secrets.token_hex(12) + ".mp4")
        self.stop = threading.Event()
        self.error = None
        self.frames = 0
        self.size = first.size
        first.thumbnail((1920, 1080))
        size = tuple(max(2, n - n % 2) for n in first.size)
        fps = 8
        writer = write_frames(
            str(self.path),
            size,
            fps=fps,
            codec="libx264",
            macro_block_size=1,
            output_params=["-preset", "veryfast"],
            ffmpeg_timeout=4,
        )
        writer.send(None)

        def append(image):
            writer.send(image.resize(size).convert("RGB").tobytes())
            self.frames += 1

        def run():
            try:
                start = time.monotonic()
                while not self.stop.wait(
                    max(0, start + self.frames / fps - time.monotonic())
                ):
                    if desktop.grant() != grant:
                        break
                    with desktop.target(grant, index) as target:
                        image = target.capture()
                    if desktop.grant() != grant or self.stop.is_set():
                        break
                    if image.size != self.size:
                        raise ValueError("View resized")
                    append(image)
            except (OSError, ValueError) as exc:
                try:
                    if desktop.grant() == grant:
                        self.error = exc
                except (OSError, ValueError):
                    pass
            except Exception as exc:
                self.error = exc
            finally:
                try:
                    writer.close()
                except Exception as exc:
                    self.error = exc

        try:
            append(first)
            self.thread = threading.Thread(target=run, daemon=True)
            self.thread.start()
        except BaseException:
            writer.close()
            raise

    def finish(self):
        self.stop.set()
        self.thread.join(5)
        if self.thread.is_alive() or self.error or not self.path.stat().st_size:
            raise ValueError("Recording incomplete") from self.error
        # FFmpeg may exit unsuccessfully without raising on stdin close.
        from imageio_ffmpeg import read_frames

        with closing(read_frames(str(self.path))) as stream:
            next(stream)  # metadata
            next(stream)  # at least one decodable frame
        return dict(file=self.path.name, frames=self.frames, fps=8)
