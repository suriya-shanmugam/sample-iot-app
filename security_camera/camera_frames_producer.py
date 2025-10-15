import os
import numpy as np
import time

from base_camera_process import BaseCameraProcess
from config import CONFIG


class PicameraFrameSource:
    def __init__(self, width, height):
        from picamera2 import Picamera2
        self.width = width
        self.height = height
        self.cap = Picamera2()
        self.cap.configure(self.cap.create_video_configuration(main={
            "format": 'RGB888',
            "size": (self.width, self.height)
        }))
        self.cap.start()

    def get_frame(self):
        return self.cap.capture_array()

    def stop(self):
        try:
            self.cap.stop()
        except Exception:
            pass


class StaticImageFrameSource:
    def __init__(self, width, height, image=None, image_path=None):
        self.width = width
        self.height = height
        self.image = None
        if image is not None:
            # Assume already resized RGB numpy array
            self.image = image
        elif image_path and os.path.exists(image_path):
            try:
                import cv2
                img = cv2.imread(image_path)
                if img is not None:
                    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                    img = cv2.resize(img, (self.width, self.height))
                    self.image = img
            except Exception:
                raise

    def get_frame(self):
        return self.image.copy()

    def stop(self):
        pass


class CameraFramesProducer(BaseCameraProcess):
    def initialize(self):
        # Choose appropriate frame source implementation
        if self.dev:
            img_path = CONFIG.get('DEV_IMAGE_PATH')
            # Try to load image into StaticImageFrameSource; it will fallback to placeholder if needed
            self.frame_source = StaticImageFrameSource(CONFIG["FRAME_WIDTH"], CONFIG["FRAME_HEIGHT"], image_path=img_path)
        else:
            self.frame_source = PicameraFrameSource(CONFIG["FRAME_WIDTH"], CONFIG["FRAME_HEIGHT"])

    def run(self):
        self.perform_initialization()

        current_frame_idx = 0
        try:
            while not self.shutdown_event.is_set():
                frame = self.frame_source.get_frame()
                if frame is None:
                    print(f"{__name__}: Frame dropped.")
                    time.sleep(0.01)
                    continue

                # Lock the specific buffer slot we're about to write to
                with self.locks[current_frame_idx]:
                    # Get a NumPy view of the shared array for this slot
                    shared_frame = np.frombuffer(self.ring_buffer[current_frame_idx].get_obj(), dtype=np.uint8)
                    shared_frame[:] = frame.flatten()
                    # Update the index of the latest available frame
                    self.latest_frame_idx.value = current_frame_idx

                # Notify all consumers that a new frame is available
                with self.new_frame_or_shutdown_condition:
                    self.new_frame_or_shutdown_condition.notify_all()

                # Move to the next slot in the ring buffer
                current_frame_idx = (current_frame_idx + 1) % CONFIG["RING_BUFFER_SIZE"]

                # Control frame rate
                time.sleep(1.0 / CONFIG["CAMERA_FPS"])
        finally:
            print(f"{self.__class__.__name__}: Shutdown signal received. Exiting.")
            # Stop the underlying frame source if it provides stop()
            try:
                if hasattr(self, 'frame_source'):
                    self.frame_source.stop()
            except Exception:
                pass
