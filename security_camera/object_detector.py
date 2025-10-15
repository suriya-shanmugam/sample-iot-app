import cv2
import numpy as np
import time

from base_camera_process import BaseCameraProcess
from config import CONFIG
from ultralytics import YOLO


bounding_box_colors = [(164,120,87), (68,148,228), (93,97,209), (178,182,133), (88,159,106),
                       (96,202,231), (159,124,168), (169,162,241), (98,118,150), (172,176,184)]

def calc_frame_rate(buffer_len=100):
    def decorator(func):
        frame_rate_buffer = []
        def wrapper(self, *args, **kwargs):
            start_time = time.perf_counter()
            result = func(self, *args, **kwargs)
            end_time = time.perf_counter()

            frame_time = end_time - start_time
            fps = 1.0 / frame_time if frame_time > 0 else 0

            frame_rate_buffer.append(fps)
            if len(frame_rate_buffer) > buffer_len:
                frame_rate_buffer.pop(0)

            self.avg_frame_rate = np.mean(frame_rate_buffer) if frame_rate_buffer else 0

            return result
        return wrapper
    return decorator

class ObjectDetector(BaseCameraProcess):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.avg_frame_rate = 0

    def initialize(self):
        self.model = YOLO(CONFIG["DETECTION_MODEL"], task='detect')

    def run(self):
        self.perform_initialization()

        last_processed_idx = -1

        while not self.shutdown_event.is_set():
            frame, idx = self.get_latest_frame(last_processed_idx)
            if frame is None:
                if self.shutdown_event.is_set():
                    break  # Shutdown signal received
                else:
                    continue
        
            self.process_detections(frame)

            last_processed_idx = idx

        self.shutdown()

    def shutdown(self):
        print("ObjectDetector: Shutdown signal received. Exiting.")
        cv2.destroyAllWindows()

    @calc_frame_rate()
    def process_detections(self, frame):
        # Run inference on frame
        results = self.model(frame, verbose=False)

        # Extract results
        detections = results[0].boxes

        # Go through each detection and get bbox coords, confidence, and class
        for i in range(len(detections)):

            # Get bounding box coordinates
            # Ultralytics returns results in Tensor format, which have to be converted to a regular Python array
            xyxy_tensor = detections[i].xyxy.cpu() # Detections in Tensor format in CPU memory
            xyxy = xyxy_tensor.numpy().squeeze() # Convert tensors to Numpy array
            xmin, ymin, xmax, ymax = xyxy.astype(int) # Extract individual coordinates and convert to int

            # Get bounding box class ID and name
            classidx = int(detections[i].cls.item())
            classname = self.model.names[classidx]

            # Get bounding box confidence
            conf = detections[i].conf.item()

            # Draw box if confidence threshold is high enough
            if conf > 0.5:
                if classname == 'person':
                    if not self.kwargs['detection_event'].is_set():
                        self.kwargs['detection_event'].set()

                color = bounding_box_colors[classidx % 10]
                cv2.rectangle(frame, (xmin,ymin), (xmax,ymax), color, 2)

                label = f'{classname}: {int(conf*100)}%'
                labelSize, baseLine = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1) # Get font size
                label_ymin = max(ymin, labelSize[1] + 10) # Make sure not to draw label too close to top of window
                cv2.rectangle(frame, (xmin, label_ymin-labelSize[1]-10), (xmin+labelSize[0], label_ymin+baseLine-10), color, cv2.FILLED) # Draw white box to put label text in
                cv2.putText(frame, label, (xmin, label_ymin-7), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1) # Draw label text
    
        cv2.putText(frame, f'FPS: {self.avg_frame_rate:0.2f}', (10,20), cv2.FONT_HERSHEY_SIMPLEX, .7, (0,255,255), 2) # Draw framerate
        cv2.imshow('YOLO detection results',frame) # Display image
        cv2.waitKey(1)