import time
import logging

from base_process import BaseProcess
from config import CONFIG
from modes import Mode

logger = logging.getLogger(__name__)

# Use lgpio (preferred) with a fallback fake implementation for dev machines
try:
    import lgpio
    _HAS_LGPIO = True
except Exception:
    lgpio = None
    _HAS_LGPIO = False


class _FakeGPIO:
    """Simple fake gpio for development/testing (logs actions)."""

    def __init__(self):
        self.BCM = "BCM"
        self.OUT = "OUT"

    def setmode(self, mode):
        logger.info("FakeGPIO: setmode(%s)", mode)

    def setup(self, pin, mode):
        logger.info("FakeGPIO: setup(pin=%s, mode=%s)", pin, mode)

    def output(self, pin, value):
        logger.info("FakeGPIO: output(pin=%s, value=%s)", pin, value)

    def cleanup(self):
        logger.info("FakeGPIO: cleanup()")


class _LGPIOWrapper:
    """Thin compatibility layer for common lgpio bindings.

    The wrapper exposes set_output(pin, value) and close(). It tries a couple of
    binding shapes so it works across different lgpio Python packages.
    """

    def __init__(self):
        if not _HAS_LGPIO:
            raise RuntimeError("lgpio not available")

        # Try object-like API first: lgpio.gpio() -> instance with write/close
        try:
            if hasattr(lgpio, "gpio"):
                self._obj = lgpio.gpio()
                self._mode = "obj"
                return
        except Exception:
            pass

        # Try C-like API: lgpio.gpiochip_open / lgpio.gpiochip_line_set_value
        try:
            if hasattr(lgpio, "gpiochip_open"):
                # open chip 0
                try:
                    self._chip = lgpio.gpiochip_open(0)
                except Exception:
                    self._chip = lgpio.gpiochip_open_by_name("gpiochip0")
                self._mode = "c"
                return
        except Exception:
            pass

        raise RuntimeError("Unsupported lgpio binding shape")

    def set_output(self, pin: int, value: bool):
        if getattr(self, "_mode", None) == "obj":
            # object API might expose write(pin, value) or gpio_write
            if hasattr(self._obj, "write"):
                self._obj.write(int(pin), 1 if value else 0)
                return
            if hasattr(self._obj, "gpio_write"):
                self._obj.gpio_write(int(pin), 1 if value else 0)
                return
            # fallback
            raise RuntimeError("lgpio object API missing write method")

        elif getattr(self, "_mode", None) == "c":
            # c API may offer gpiochip_line_set_value(handle, line, value)
            if hasattr(lgpio, "gpiochip_line_set_value"):
                lgpio.gpiochip_line_set_value(self._chip, int(pin), 1 if value else 0)
                return
            if hasattr(lgpio, "gpio_write"):
                lgpio.gpio_write(self._chip, int(pin), 1 if value else 0)
                return
            raise RuntimeError("lgpio c API missing write function")

    def close(self):
        try:
            if getattr(self, "_mode", None) == "obj" and hasattr(self._obj, "close"):
                self._obj.close()
        except Exception:
            pass
        try:
            if getattr(self, "_mode", None) == "c" and hasattr(lgpio, "gpiochip_close"):
                lgpio.gpiochip_close(self._chip)
        except Exception:
            pass


# choose implementation
_GPIO_IMPL = None


class LedController(BaseProcess):
    """Monitors shared mode value and lights one LED per mode.

    Behavior:
    - Uses CONFIG['LED_PINS'] mapping if available, otherwise sensible defaults.
    - When mode changes, sets the corresponding pin HIGH and turns others LOW.
    - Runs until shutdown_event is set.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mode_value = self.kwargs.get('mode_value')

    def initialize(self):
        # Pins mapping: { 'manual': pin, 'sentry': pin }
        pins = CONFIG.get('LED_PINS')
        if not pins:
            raise ValueError("LedController: LED_PINS not configured in CONFIG")

        self.led_pins = {k: int(v) for k, v in pins.items()}

        # Setup GPIO: try to use lgpio wrapper, otherwise fake
        self._hw = None
        self._fake = None
        if _HAS_LGPIO:
            try:
                self._hw = _LGPIOWrapper()
            except Exception as e:
                logger.warning("LedController: lgpio init failed, falling back to fake GPIO: %s", e)

        if self._hw is None:
            self._fake = _FakeGPIO()
            try:
                self._fake.setmode(self._fake.BCM)
            except Exception:
                pass
            for p in self.led_pins.values():
                try:
                    self._fake.setup(p, self._fake.OUT)
                    self._fake.output(p, False)
                except Exception as e:
                    logger.debug("LedController: fake setup failed for pin %s: %s", p, e)
        else:
            # With lgpio we assume we can directly call set_output
            for p in self.led_pins.values():
                try:
                    self._hw.set_output(p, False)
                except Exception as e:
                    logger.warning("LedController: failed to set initial state for pin %s: %s", p, e)

        # Remember last mode so we can change only on transitions
        self.last_mode = None
        logger.info("LedController: Initialized with pins %s (hardware_gpio=%s)", self.led_pins, bool(self._hw))

    def _apply_mode(self, mode: Mode):
        # If unknown mode, turn all off
        if not isinstance(mode, Mode):
            logger.warning("LedController: Unknown mode %s - turning all LEDs off", mode)
            for p in self.led_pins.values():
                try:
                    if self._hw:
                        self._hw.set_output(p, False)
                    else:
                        self._fake.output(p, False)
                except Exception as e:
                    logger.error(e)
            return

        # Map Mode -> key
        key = 'manual' if mode == Mode.MANUAL else 'sentry'

        for k, p in self.led_pins.items():
            val = (k == key)
            try:
                if self._hw:
                    self._hw.set_output(p, val)
                else:
                    self._fake.output(p, val)
            except Exception as e:
                logger.error(e)
        logger.info("LedController: applied mode %s (led=%s)", mode.name.lower(), key)

    def run(self):
        self.perform_initialization()

        while not self.shutdown_event.is_set():
            try:
                mode_obj = self.mode_value
                if mode_obj is None:
                    time.sleep(0.5)
                    continue

                # Read current mode (int) and convert to Mode
                try:
                    cur = Mode(int(mode_obj.value))
                except Exception:
                    cur = None

                if cur != self.last_mode:
                    self._apply_mode(cur)
                    self.last_mode = cur

            except Exception as e:
                logger.exception("LedController: exception in run loop: %s", e)

            time.sleep(0.25)

        # Cleanup: turn all LEDs off first, then close interfaces
        try:
            for p in self.led_pins.values():
                try:
                    if getattr(self, "_hw", None):
                        self._hw.set_output(p, False)
                    elif getattr(self, "_fake", None):
                        self._fake.output(p, False)
                except Exception as e:
                    logger.debug("LedController: error turning off pin %s during cleanup: %s", p, e)

            if getattr(self, "_hw", None):
                try:
                    self._hw.close()
                except Exception as e:
                    logger.debug("LedController: error closing lgpio wrapper: %s", e)
            else:
                try:
                    if hasattr(self._fake, "cleanup"):
                        self._fake.cleanup()
                except Exception as e:
                    logger.debug("LedController: error in fake.cleanup(): %s", e)
        except Exception as e:
            logger.debug("LedController: unexpected error during cleanup: %s", e)

        logger.info("LedController: Shutdown complete")
