import multiprocessing as mp
import time
import os
import sys
import argparse
import logging

from camera_frames_producer import CameraFramesProducer
from config import CONFIG
from object_detector import ObjectDetector
from video_saver import VideoSaver
from web_server import WebServer
from servo_controller import ServoController
from led_controller import LedController
from modes import Mode


# --- Main Execution Block ---
if __name__ == '__main__':
    # Configure root logger early so child processes inherit handlers/level
    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(processName)s] %(levelname)s: %(message)s')
    logger = logging.getLogger(__name__)

    parser = argparse.ArgumentParser()
    parser.add_argument('--dev', action='store_true', help='Run processes in development mode')
    args = parser.parse_args()

    if not os.path.exists(CONFIG["DETECTION_MODEL"]):
        logger.error('Model path is invalid or model was not found: %s', CONFIG["DETECTION_MODEL"])
        sys.exit(0)

    # 1. Create shared memory objects
    buffer_size = CONFIG["FRAME_HEIGHT"] * CONFIG["FRAME_WIDTH"] * 3
    ring_buffer = [mp.Array('B', buffer_size) for _ in range(CONFIG["RING_BUFFER_SIZE"])]
    locks = [mp.Lock() for _ in range(CONFIG["RING_BUFFER_SIZE"])]
    latest_frame_idx = mp.Value('i', -1) # 'i' for integer, -1 indicates no frame yet
    detection_event = mp.Event()
    shutdown_event = mp.Event()
    shutdown_condition = mp.Condition()
    new_frame_or_shutdown_condition = mp.Condition()
    # Servo control shared state
    servo_mode = mp.Value('i', int(Mode.MANUAL))  # 0 = manual, 1 = sentry
    servo_command_queue = mp.Queue()

    camera_process_kwargs = {
        "ring_buffer": ring_buffer,
        "locks": locks,
        "latest_frame_idx": latest_frame_idx,
        "new_frame_or_shutdown_condition": new_frame_or_shutdown_condition,
    }

    # 2. Instantiate the processes with status pipes
    process_defs = [
        (CameraFramesProducer, camera_process_kwargs),
        (ObjectDetector, {"detection_event": detection_event} | camera_process_kwargs),
        (VideoSaver, {"detection_event": detection_event} | camera_process_kwargs),
        (WebServer, {"mode_value": servo_mode, "servo_command_queue": servo_command_queue} | camera_process_kwargs),
        (ServoController, {"mode_value": servo_mode, "servo_command_queue": servo_command_queue}),
        (LedController, {"mode_value": servo_mode}),
    ]

    processes = []
    status_pipes = []
    for proc_cls, kwargs in process_defs:
        parent_conn, child_status_pipe = mp.Pipe()
        # Inject dev flag into each process kwargs so subclasses can access it via self.dev
        proc_kwargs = dict(kwargs)
        proc_kwargs['dev'] = args.dev
        p = proc_cls(shutdown_event, shutdown_condition, child_status_pipe, **proc_kwargs)
        processes.append(p)
        status_pipes.append(parent_conn)

    logger.info("Main: Starting all processes...")
    for p in processes:
        p.start()

    # Wait for all processes to report status
    all_ok = True
    for conn in status_pipes:
        if conn.poll(5):  # Wait up to 5 seconds
            status = conn.recv()
        else:
            status = "timeout"
        logger.info(f"Main: Process status: {status}")
        if not (status == "ok"):
            all_ok = False

    if not all_ok:
        logger.error("Main: One or more processes failed to initialize. Shutting down.")
        shutdown_event.set()
        # Wake up all waiting processes
        with new_frame_or_shutdown_condition:
            new_frame_or_shutdown_condition.notify_all()

    try:
        # Keep the main process alive until Ctrl+C is pressed or shutdown_event is set
        while not shutdown_event.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Main: Shutdown signal received. Terminating processes.")
        shutdown_event.set()
        with shutdown_condition:
            shutdown_condition.notify_all()
        with new_frame_or_shutdown_condition:
            new_frame_or_shutdown_condition.notify_all()
    finally:
        # Wait for all processes to finish cleanly
        for p in processes:
            p.join()
        logger.info("Main: All processes terminated.")
