import multiprocessing as mp
import signal

from config import CONFIG


class BaseProcess(mp.Process):
    """A base class for our processes to handle initialization, shutdown, and shared state."""
    def __init__(self, shutdown_event, shutdown_condition, status_pipe, **kwargs):
        super().__init__()
        self.shutdown_event = shutdown_event
        self.shutdown_condition = shutdown_condition
        self.status_pipe = status_pipe

        # Allow subclasses to get other shared objects
        self.kwargs = kwargs

        # Support a development mode flag that may be passed in via kwargs or main launcher
        # Make it accessible as self.dev (bool)
        self.dev = bool(self.kwargs.get('dev', False))

    def perform_initialization(self):
        """Wrapper to call the subclass's initialize method and handle exceptions."""
        try:
            print(f"Initializing {self.__class__.__name__}...")
            # If in dev mode, print that info for easier debugging
            if getattr(self, 'dev', False):
                print(f"{self.__class__.__name__}: Running in DEV mode")
            self.initialize()
            self._initialization_ok()
        except Exception as e:
            error = f"Initializating {self.__class__.__name__} failed: {e}"
            print(error)
            self._initialization_failed(error)
            raise

        # Ignore SIGINT in child processes to allow graceful shutdown from the main process
        signal.signal(signal.SIGINT, signal.SIG_IGN)

        print(f"Initialized {self.__class__.__name__}.")


    def initialize(self):
        """To be overridden by subclasses for any initialization logic."""
        raise NotImplementedError("Subclasses must implement this method")

    def _initialization_ok(self):
        """Send an 'ok' status message to the parent process if a status pipe is provided."""
        if self.status_pipe:
            self.status_pipe.send("ok")

    def _initialization_failed(self, message):
        """Send a 'fail' status message to the parent process if a status pipe is provided."""
        if self.status_pipe:
            self.status_pipe.send(f"fail:{message}")