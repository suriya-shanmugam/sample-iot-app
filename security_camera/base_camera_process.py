import numpy as np

from base_process import BaseProcess
from config import CONFIG


class BaseCameraProcess(BaseProcess):
    """A base class for our processes to handle sharing camera frames in shared memory."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ring_buffer = kwargs.get("ring_buffer")
        self.locks = kwargs.get("locks")
        self.latest_frame_idx = kwargs.get("latest_frame_idx")
        self.new_frame_or_shutdown_condition = kwargs.get("new_frame_or_shutdown_condition")

    def get_latest_frame(self, last_frame_idx):
        """Helper method to get the latest frame from the ring buffer."""
        while not self.shutdown_event.is_set():
            with self.new_frame_or_shutdown_condition:
                self.new_frame_or_shutdown_condition.wait()

            if self.shutdown_event.is_set():
                return None  # Shutdown signal received

            idx = self.latest_frame_idx.value
            if idx == -1:
                return None  # No frame available yet

            if idx > -1 and idx != last_frame_idx:
                with self.locks[idx]:
                    shared_frame_view = np.frombuffer(self.ring_buffer[idx].get_obj(), dtype=np.uint8)
                    local_frame = shared_frame_view.copy().reshape((CONFIG["FRAME_HEIGHT"], CONFIG["FRAME_WIDTH"], 3))
                return local_frame, idx