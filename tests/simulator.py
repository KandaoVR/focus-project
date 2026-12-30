"""A pretend Focus in a synthetic room, with the latency measured on the real one."""
import base64
import time

import cv2
import numpy as np

from focus.neck import GAIN
from focus.slam import project, rays, rotation

FOCAL = 410.


def panorama(seed=3):
    """Equirectangular room, 10 px per degree, +/-120 by +/-50 degrees."""
    rng = np.random.default_rng(seed)
    image = np.full((1000, 2400, 3), 150, np.uint8)
    for _ in range(1500):
        x, y = rng.integers(0, 2400), rng.integers(0, 1000)
        w, h = rng.integers(8, 90, 2)
        color = tuple(int(c) for c in rng.integers(20, 235, 3))
        if rng.random() < .5:
            cv2.rectangle(image, (x, y), (x+w, y+h), color, -1)
        else:
            cv2.circle(image, (x, y), w//2, color, -1)
    return cv2.GaussianBlur(image, (3, 3), 0)


class Room:
    def __init__(self, focal=FOCAL):
        self.image, self.focal = panorama(), focal
        # Solve a coarse grid exactly and interpolate. Error stays under a tenth of a pixel.
        v, u = np.mgrid[0:361:8, 0:641:8]
        self.pixels = np.column_stack([u.ravel(), v.ravel()])
        y, x = np.mgrid[0:360, 0:640].astype(np.float32) / 8
        self.fine = x, y

    def view(self, pose):
        d = rays(self.pixels, pose, self.focal)
        yaw = np.degrees(np.arctan2(d[:, 0], d[:, 2]))
        pitch = np.degrees(np.arctan2(d[:, 1], np.hypot(d[:, 0], d[:, 2])))
        grid = np.dstack([(yaw+120)*10, (pitch+50)*10]).reshape(46, 81, 2).astype(np.float32)
        where = cv2.remap(grid, *self.fine, cv2.INTER_LINEAR)
        return cv2.remap(self.image, where, None, cv2.INTER_LINEAR)


class FakeStudio:
    """Accepts relative moves only. Like the hardware, a new command replaces the last."""

    def __init__(self, clock=time.monotonic, frame_time=lambda: None):
        self.clock, self.frame_time, self.room = clock, frame_time, Room()
        self.mode, self.status = "manual", {}
        self.a = self.b = np.array([0., 0.])
        self.t = -9.
        self.log = []
        self.zoom = 0
        self.deaf = 0                  # drop this many zoom commands, as Studio does

    def pose(self, at=None):
        t = (self.clock() if at is None else at) - self.t - .33
        distance = np.linalg.norm(self.b - self.a)
        return self.a + (self.b - self.a) * np.clip(t * 42 / max(distance, .01), 0, 1)

    def motor_running(self):
        return not np.allclose(self.pose(), self.b)

    def call(self, name, **args):
        self.log.append((self.clock(), name, args))
        if name == "get_device_status":
            return dict(dict(device_connected=True, is_upgrading=False, privacy_mode_active=False,
                             virtual_camera_enabled=False, preview_enabled=True, current_mode=self.mode), **self.status)
        if name == "set_zoom":
            if self.deaf:
                self.deaf -= 1
            else:
                self.zoom = args["level"]
        if name == "get_camera_settings":
            return dict(zoom_level=self.zoom)
        if name == "reset_gimbal":
            self.a = self.pose()
            self.b, self.t = np.zeros(2), self.clock()
        if name == "move_gimbal":
            assert self.zoom == 0, "moved while zoomed in"
            assert self.mode == "manual"
            self.a = self.pose()
            step = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[args["direction"]]
            self.b, self.t = np.clip(self.a + np.array(step) * args["angle"] / GAIN,
                                     [-140 / GAIN, -90 / GAIN], [130 / GAIN, 90 / GAIN]), self.clock()
        return {}

    def command(self, name, **args):
        self.call(name, **args)
        if name == "set_ai_tracking":
            self.mode = "ai_tracking"
        if name == "set_control_mode":
            self.mode = args["mode"]

    def raw(self, name, **args):
        self.frame_time()
        view = self.room.view(self.pose(self.clock() - .08))
        if self.zoom:
            view = cv2.warpAffine(view, cv2.getRotationMatrix2D((320, 180), 0, 1 + .0093*self.zoom), (640, 360))
        jpg = cv2.imencode(".jpg", view)[1].tobytes()
        return dict(content=[dict(type="image", data=base64.b64encode(jpg).decode())])


class Walker:
    """Stands in for the face detector: a person at a world bearing, facing us or not."""

    def __init__(self, studio):
        self.studio, self.at, self.facing = studio, None, False

    def detect(self, frame):
        if self.at is None:
            return 1, None
        ray = rays([[320, 180]], self.at, FOCAL)
        pose = self.studio.pose(self.studio.clock() - .08)
        if (ray @ rotation(*pose))[0, 2] < .3:
            return 1, None
        x, y = project(ray, pose, FOCAL)[0]
        if not (30 < x < 610 and 30 < y < 330):
            return 1, None
        nose = x if self.facing else x + 14
        return 1, np.float32([[x-30, y-38, 60, 76, x-15, y-10, x+15, y-10, nose, y+5,
                               x-10, y+20, x+10, y+20, .95]])


class Recognizer:
    def __init__(self, vector=(1, 0, 0)):
        self.vector = np.float32(vector)

    def alignCrop(self, image, face):
        return image

    def feature(self, crop):
        return self.vector.copy()
