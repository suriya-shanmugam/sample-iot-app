import cv2
import subprocess
import os
import datetime
import numpy as np
import shutil
import time

from base_camera_process import BaseCameraProcess
from config import CONFIG

class VideoSaver(BaseCameraProcess):
    def initialize(self):
        # Ensure clips directory exists
        clips_dir = CONFIG.get('CLIPS_DIR', 'clips')
        try:
            os.makedirs(clips_dir, exist_ok=True)
        except Exception as e:
            raise Exception(f"{__name__}: Could not create clips directory '{clips_dir}': {e}")

        # Check for at least 10 MB of free disk space
        total, used, free = shutil.disk_usage(clips_dir)
        if free < 10 * 1024 * 1024:
            raise Exception(f"{__name__}: Not enough disk space in '{clips_dir}' (less than 10 MB).")

        # store directory for use when saving
        self.clips_dir = clips_dir

    def run(self):
        self.perform_initialization()

        while not self.shutdown_event.is_set():
            # Wait for an event, with a timeout to allow checking the shutdown flag
            event_is_set = self.kwargs['detection_event'].wait(timeout=1.0)

            if event_is_set:
                print("Saver: Event received! Starting recording.")
                timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                filename = f"detection_{timestamp}.mp4"
                filepath = os.path.join(self.clips_dir, filename)

                # Try to pipe frames into ffmpeg for H.264 + yuv420p output (browser-friendly)
                fps = CONFIG.get('CAMERA_FPS', 30)
                w = CONFIG["FRAME_WIDTH"]
                h = CONFIG["FRAME_HEIGHT"]
                ffmpeg_cmd = [
                    'ffmpeg', '-y',
                    '-f', 'rawvideo',
                    '-vcodec', 'rawvideo',
                    '-pixel_format', 'bgr24',
                    '-video_size', f'{w}x{h}',
                    '-framerate', str(fps),
                    '-i', '-',
                    '-c:v', 'libx264',
                    '-preset', 'veryfast',
                    '-crf', '23',
                    '-pix_fmt', 'yuv420p',
                    filepath
                ]

                proc = None
                use_ffmpeg = True
                try:
                    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
                except Exception as e:
                    print(f"VideoSaver: ffmpeg not available or failed to start ({e}), falling back to OpenCV writer.")
                    use_ffmpeg = False

                writer = None
                if not use_ffmpeg:
                    fourcc = cv2.VideoWriter_fourcc(*'mpv4')
                    writer = cv2.VideoWriter(filepath, fourcc, float(fps), (w, h))

                start_time = time.time()
                last_saved_idx = -1

                try:
                    while time.time() - start_time < CONFIG["RECORDING_SECONDS"]:
                        if self.shutdown_event.is_set():
                            break

                        frame, idx = self.get_latest_frame(last_saved_idx)
                        if frame is None:
                            if self.shutdown_event.is_set():
                                print("VideoSaver: Shutdown signal received during recording, saving partial video.")
                                break  # Shutdown signal received
                            else:
                                continue

                        # Write using ffmpeg stdin (raw bgr24) or fallback writer
                        if use_ffmpeg and proc and proc.stdin:
                            try:
                                proc.stdin.write(frame.tobytes())
                            except BrokenPipeError:
                                print("VideoSaver: ffmpeg pipe broken; stopping write.")
                                break
                        elif writer is not None:
                            writer.write(frame)

                        last_saved_idx = idx
                finally:
                    if use_ffmpeg and proc is not None:
                        try:
                            proc.stdin.close()
                        except Exception:
                            pass
                        proc.wait()
                    if writer is not None:
                        writer.release()

                print(f"VideoSaver: Video saved to {filepath}")
                self.kwargs['detection_event'].clear()

        print("VideoSaver: Shutdown signal received. Exiting.")