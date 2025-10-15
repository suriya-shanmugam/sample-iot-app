# Raspberry Pi Security Camera

The security camera uses a single producer-multiple consumer pattern as only one process can access the camera at a time. The producer reads camera frames and pushes them into a ringbuffer in shared memory for consumers to read. Consumers are then able to perform actions such as streaming them to a web browser, saving them to a file on disk, or running object detection on frames.

## Setup Instructions

### Instantiate venv
```
python3 -m venv --system-site-packages venv
source venv/bin/activate
```

### Install python dependencies
```
pip install ultralytics ncnn flask picamera2
pip install numpy==2.3.3 simplejpeg==1.8.2
```

### Download and convert yolo model for rpi
```
yolo detect predict model=yolo12n.pt
yolo export model=yolo12n.pt format=ncnn
```

## Running the security camera
```
python3 security_camera.py
```
