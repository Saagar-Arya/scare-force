"""Cameras on the CSI port: one, or several on an Arducam Multi Camera Adapter V2.2 (two Camera
Module 3 Wides and an IMX219-160 IR-CUT). Sensor mode, frame size, tuning file and exposure come
per sensor model from camera.models, so each camera keeps its full field of view and aspect.

The Pi 4 has one CSI port, so with the adapter only one camera streams at a time. select(i) closes
the open camera and opens the i-th one (about 0.5 s; libcamera keeps each camera's exposure and
white balance, so the first frame is already usable). read() returns one RGB frame from the open
camera as a (h, w, 3) uint8 array.

Self-test: python -m scare.camera   (a frame from every camera -> camera_test_<n>.jpg)
"""

import os
import re

import numpy as np

# libcamera logs a few INFO lines on every open; switching cameras would bury the controller's log
os.environ.setdefault("LIBCAMERA_LOG_LEVELS", "*:WARN")


class Camera:
    def __init__(self, cfg: dict):
        """cfg: config.yaml's camera section."""
        from picamera2 import Picamera2

        ids, exposure_value = cfg["ids"], cfg["exposure_value"]
        # Picamera2(n) opens the n-th entry of this (sorted) list, which is not always the one whose
        # "Num" is n, so go by position. Same order as `rpicam-hello --list-cameras`.
        info = Picamera2.global_camera_info()
        found = list(range(len(info)))
        self.ids = [n for n in ids if n in found]  # libcamera camera numbers, in switching order
        # "camera 2 (port B imx219)": the adapter's i2c@0..3 in the camera's Id are ports A..D
        self.names = []
        for n in self.ids:
            m = re.search(r"pca@70/i2c@(\d)/", info[n]["Id"])
            port = f"port {'ABCD'[int(m.group(1))]} " if m else ""
            self.names.append(f"camera {n} ({port}{info[n]['Model']})")
        self.models = [info[n]["Model"] for n in self.ids]
        settings = cfg["models"]
        unknown = sorted(set(self.models) - set(settings))
        if unknown:
            raise ValueError(f"camera.models has no settings for {unknown}")
        self.settings = [settings[m] for m in self.models]
        self.sizes = [tuple(s["size"]) for s in self.settings]  # (w, h) of each camera's frames
        for n in ids:
            if n not in found:
                print(f"[camera] camera {n} not found (have {found}), skipping it", flush=True)
        if not self.ids:
            raise RuntimeError(f"none of cameras {list(ids)} found (have {found})")
        # auto-exposure compensation per camera: its model's exposure_value, else camera.exposure_value
        self.evs = [float(st.get("exposure_value", exposure_value)) for st in self.settings]
        for m, ev in zip(self.models, self.evs):
            if not -8.0 <= ev <= 8.0:
                raise ValueError(f"exposure_value for {m} must be in [-8, 8] stops, got {ev}")
        rotation = cfg.get("rotation", 0)
        if rotation not in (0, 180):
            raise ValueError(f"camera.rotation must be 0 or 180, got {rotation}")
        from libcamera import Transform
        # flipped on the sensor itself (both ways = 180 degrees): no CPU cost, no image processing
        self.transform = Transform(hflip=1, vflip=1) if rotation == 180 else Transform()
        self.cam = None
        self.current = None  # index into self.ids of the open camera
        self.select(0)

    def select(self, i: int) -> None:
        """Close the open camera and stream from self.ids[i] instead."""
        if i == self.current:
            return
        from picamera2 import Picamera2

        if self.cam is not None:
            self.cam.close()
        s = self.settings[i]
        tuning = Picamera2.load_tuning_file(s["tuning"]) if s.get("tuning") else None
        self.cam = Picamera2(self.ids[i], tuning=tuning)
        mode = s.get("sensor_mode")
        self.cam.configure(
            self.cam.create_preview_configuration(main={"size": self.sizes[i], "format": "RGB888"},
                                                  sensor={"output_size": tuple(mode)} if mode else {},
                                                  transform=self.transform,
                                                  controls={"ExposureValue": self.evs[i]})
        )
        self.cam.start()
        self.current = i

    def read(self) -> np.ndarray:
        # picamera2's "RGB888" is BGR in memory; flip to RGB
        return self.cam.capture_array()[..., ::-1].copy()

    def read_meta(self) -> tuple[np.ndarray, dict]:
        """One RGB frame and its metadata (Lux, ExposureTime in us, AnalogueGain, ...)."""
        req = self.cam.capture_request()
        try:
            return req.make_array("main")[..., ::-1].copy(), req.get_metadata()
        finally:
            req.release()

    def lock_exposure(self, md: dict) -> None:
        """Fix exposure time and gain at md's values (white balance stays automatic), so the
        camera's own brightness changes don't look like motion. Lasts until the camera is
        reopened (select) or auto_exposure()."""
        self.cam.set_controls({"AeEnable": False, "ExposureTime": int(md["ExposureTime"]),
                               "AnalogueGain": float(md["AnalogueGain"])})

    def auto_exposure(self) -> None:
        self.cam.set_controls({"AeEnable": True})

    def close(self) -> None:
        if self.cam is not None:
            self.cam.close()
            self.cam = None


if __name__ == "__main__":
    import time

    import cv2

    from . import load_config

    cam = Camera(load_config()["camera"])
    for i, n in enumerate(cam.ids):
        t = time.perf_counter()
        cam.select(i)
        frame = cam.read()
        cv2.imwrite(f"camera_test_{n}.jpg", frame[..., ::-1])
        print(f"[camera] {cam.names[i]}: frame {frame.shape} saved to camera_test_{n}.jpg "
              f"({(time.perf_counter() - t) * 1000:.0f} ms)")
    cam.close()
