import time
import logging
import board
from adafruit_motor import servo as adafruit_servo
from adafruit_pca9685 import PCA9685
from base_process import BaseProcess
from config import CONFIG
from modes import Mode, Direction

logger = logging.getLogger(__name__)


class ServoController(BaseProcess):
    """Controls a servo driven by PCA9685.

    - Sentry mode: sweep left<->right continuously, waiting 2s at each end.
    - Manual mode: accepts LEFT/RIGHT commands and moves 15° per command.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mode_value = self.kwargs.get('mode_value')
        self.servo_command_queue = self.kwargs.get('servo_command_queue')

    def initialize(self):
        # Servo channel mapping
        servo_channel = CONFIG.get('SERVO_CHANNEL', None)
        if servo_channel is None:
            raise ValueError("ServoController: SERVO_CHANNEL not configured in CONFIG")

        # PCA9685 setup
        try:
            self.i2c = board.I2C()
            self.pca = PCA9685(self.i2c)
            self.pca.frequency = 50
            self.servo_channel = self.pca.channels[servo_channel]
            # Adafruit servo wrapper handles angle clamping
            self.servo = adafruit_servo.Servo(self.servo_channel)
        except Exception as e:
            logger.exception("ServoController: PCA9685 init failed: %s", e)
            self.pca = None
            self.servo = None

        # Shared state
        self.mode = self.mode_value
        self.command_queue = self.servo_command_queue

        # Servo configuration
        self.min_angle = -90
        self.max_angle = 90
        self.step_deg = 2
        self.manual_step_deg = 15

        # Keep a typed current angle (degrees)
        self.current_angle = 0
        try:
            if self.servo:
                self.servo.angle = 90  # Adafruit servo maps 0-180, but wrapper may accept degrees; we normalize below
                # Set center using our convention: 0 degrees
                self._set_servo_angle(0)
        except Exception:
            pass

        logger.info("ServoController: Initialized (pca=%s)", self.pca is not None)

    def _set_servo_angle(self, deg):
        # Clamp into configured range
        deg = max(self.min_angle, min(self.max_angle, int(round(deg))))
        self.current_angle = deg
        if not self.servo:
            logger.debug("ServoController: pretend set angle %d", deg)
            return
        # adafruit_servo.Servo expects 0..180 (or accepts negative depending on wrapper); translate
        # Map our -90..+90 to 0..180
        hw_angle = int((deg - self.min_angle) * 180.0 / (self.max_angle - self.min_angle))
        try:
            self.servo.angle = hw_angle
            logger.debug("ServoController: servo set to hw_angle=%s (deg=%s)", hw_angle, deg)
        except Exception as e:
            logger.exception("ServoController: failed to set servo angle: %s", e)

    def _sweep_once(self, left_to_right=True):
        if left_to_right:
            rng = range(self.min_angle, self.max_angle + 1, self.step_deg)
        else:
            rng = range(self.max_angle, self.min_angle - 1, -self.step_deg)
        for a in rng:
            if self.shutdown_event.is_set() or self.mode.value != Mode.SENTRY:
                return
            self._set_servo_angle(a)
            time.sleep(0.02)  # ~20ms per step to make sweep smooth

    def run(self):
        self.perform_initialization()

        while not self.shutdown_event.is_set():
            try:
                current_mode = Mode(int(self.mode.value)) if self.mode is not None else Mode.MANUAL
            except Exception:
                current_mode = Mode.MANUAL

            if current_mode == Mode.SENTRY:
                logger.info("ServoController: entering SENTRY sweep loop")
                # Sweep left->right then right->left continuously
                while not self.shutdown_event.is_set() and self.mode.value == Mode.SENTRY:
                    self._sweep_once(left_to_right=True)
                    # wait 2s at end, break early if mode/shutdown changed
                    for _ in range(20):
                        if self.shutdown_event.is_set() or self.mode.value != Mode.SENTRY:
                            break
                        time.sleep(0.1)
                    self._sweep_once(left_to_right=False)
                    for _ in range(20):
                        if self.shutdown_event.is_set() or self.mode.value != Mode.SENTRY:
                            break
                        time.sleep(0.1)
                logger.info("ServoController: exiting SENTRY sweep loop")

            elif current_mode == Mode.MANUAL:
                try:
                    command = self.command_queue.get(timeout=0.5)
                    if command == Direction.LEFT.value:
                        logger.info("ServoController: Manual - move left %s deg", self.manual_step_deg)
                        self._set_servo_angle(self.current_angle + self.manual_step_deg)
                    elif command == Direction.RIGHT.value:
                        logger.info("ServoController: Manual - move right %s deg", self.manual_step_deg)
                        self._set_servo_angle(self.current_angle - self.manual_step_deg)
                    else:
                        logger.warning("ServoController: Manual - unknown command %s", command)
                except Exception:
                    # queue empty or other issue; just continue
                    pass

            time.sleep(0.05)

        # Cleanup
        try:
            if self.pca:
                # release channel by setting 0 and deinit
                self.servo_channel.duty_cycle = 0
                self.pca.deinit()
        except Exception:
            pass

        logger.info("ServoController: Shutdown signal received. Exiting.")
