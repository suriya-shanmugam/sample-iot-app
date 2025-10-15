# --- Configuration ---
CONFIG = {
    "FRAME_WIDTH": 640,
    "FRAME_HEIGHT": 480,
    "MJPEG_PORT": 8000,
    "RING_BUFFER_SIZE": 30,  # Number of frames in the buffer
    "DETECTION_FPS": 5,
    "FPS_AVG_LEN": 200,
    "DETECTION_MODEL": "yolo12n_ncnn_model",
    "DETECTION_PREVIEW": True,
    "RECORDING_SECONDS": 10,
    "CAMERA_INDEX": 0,
    "CAMERA_FPS": 30,
    "DEV_IMAGE_PATH": "assets/dev.jpg",
    "CLIPS_DIR": "clips",
    "LED_PINS": {'manual': 21, 'sentry': 20},
    "SERVO_CHANNEL": 0,
}
