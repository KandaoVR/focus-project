"""Rotation-only visual SLAM for a pan/tilt head on a fixed base.

The motor reports no angle, so the room itself is the encoder. Keyframes hold SIFT
points as world rays. Each new frame is solved for (yaw, pitch) against its nearest
keyframes. Degrees, right and down positive, zero where the app woke up. No depth.
"""
from dataclasses import dataclass

import cv2
import numpy as np

CENTER = np.array([320., 180.])


def rotation(yaw, pitch):
    a, b = np.radians([yaw, pitch])
    pan = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    tilt = np.array([[1, 0, 0], [0, np.cos(b), np.sin(b)], [0, -np.sin(b), np.cos(b)]])
    return pan @ tilt


def rays(pixels, pose, focal):
    d = np.column_stack([(np.asarray(pixels, float).reshape(-1, 2) - CENTER) / focal,
                         np.ones(len(np.atleast_2d(pixels)))])
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return d @ rotation(*pose).T


def project(world, pose, focal):
    d = world @ rotation(*pose)
    return d[:, :2] / np.maximum(d[:, 2:], .05) * focal + CENTER


def bearing(pixel, pose, focal):
    """World yaw and pitch of one image point."""
    x, y, z = rays([pixel], pose, focal)[0]
    return np.degrees([np.arctan2(x, z), np.arctan2(y, np.hypot(x, z))])


def solve(world, pixels, pose, focal):
    """Robust two-parameter fit. Returns pose and inlier count."""
    pose = np.array(pose, float)
    for scale in (60, 60, 25, 10, 5, 3, 3):
        error = project(world, pose, focal) - pixels
        w = 1 / (1 + (np.linalg.norm(error, axis=1) / scale) ** 2)
        J = np.stack([(project(world, pose + d, focal) - error - pixels) / .1
                      for d in ([.1, 0], [0, .1])], axis=-1)
        A = np.einsum("n,nki,nkj->ij", w, J, J) + 1e-6 * np.eye(2)
        step = np.linalg.solve(A, -np.einsum("n,nki,nk->i", w, J, error))
        pose += np.clip(step, -15, 15)
    error = np.linalg.norm(project(world, pose, focal) - pixels, axis=1)
    return pose, int((error < 4).sum())


@dataclass
class Keyframe:
    pose: np.ndarray
    rays: np.ndarray
    descriptors: np.ndarray


class Map:
    # The focal length that explains eight pairs of real views best. Asking the motor how far it
    # turned gave 440 to 520, because it turns too far, and a map with a wrong scale loses itself.
    def __init__(self, focal=410., limit=40):
        self.focal, self.limit = focal, limit
        self.reset()

    def reset(self):
        self.frames = []
        self.pose = np.zeros(2)
        self.tracked = False
        self.inliers = 0
        self.cursor = 0
        self.matched = np.empty((0, 2))  # points in this frame that the map explains
        self.on_keyframe = getattr(self, "on_keyframe", lambda frame, pose, boxes: None)
        self.places = {"home": np.zeros(2)}

    def extract(self, gray, boxes=()):
        """People move, rooms do not. Mask each head and the torso under it."""
        mask = np.full(gray.shape, 255, np.uint8)
        for x, y, w, h in boxes:
            cv2.rectangle(mask, (int(x-.7*w), int(y-.5*h)), (int(x+1.7*w), gray.shape[0]), 0, -1)
        points, d = cv2.SIFT_create(nfeatures=500, contrastThreshold=.018).detectAndCompute(gray, mask)
        return np.float32([p.pt for p in points]).reshape(-1, 2), d

    def match(self, keyframe, descriptors):
        pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(descriptors, keyframe.descriptors, k=2)
        return [(m.queryIdx, m.trainIdx) for p in pairs if len(p) == 2
                for m, n in [p] if m.distance < .72 * n.distance]

    def locate(self, points, descriptors, guess):
        """Try nearby keyframes, then a few more each frame while lost."""
        if descriptors is None or len(points) < 12 or not self.frames:
            return None
        order = sorted(range(len(self.frames)),
                       key=lambda i: np.linalg.norm(self.frames[i].pose - guess))
        chosen = order[:3]
        if not self.tracked and len(order) > 3:
            rest = order[3:]
            chosen += [rest[(self.cursor + i) % len(rest)] for i in range(min(3, len(rest)))]
            self.cursor += 3
        best = None
        world, pixels = [], []
        for i in chosen:
            k = self.frames[i]
            good = self.match(k, descriptors)
            if len(good) < 10:
                continue
            q, t = np.array(good).T
            pose, count = solve(k.rays[t], points[q], k.pose, self.focal)
            # Out of focus only a tenth may agree, and still be right. By chance no more than a few ever do.
            if count >= max(12, .1 * len(good)):
                world.append(k.rays[t]); pixels.append(points[q])
                if best is None or count > best[1]:
                    best = pose, count
        if best is None:
            return None
        world, pixels = np.vstack(world), np.vstack(pixels)
        pose, count = solve(world, pixels, best[0], self.focal)
        self.matched = pixels[np.linalg.norm(project(world, pose, self.focal) - pixels, axis=1) < 4]
        return pose, count

    def add(self, points, descriptors, pose):
        if descriptors is None or len(points) < 25 or len(self.frames) >= self.limit:
            return False
        self.frames.append(Keyframe(np.array(pose, float), rays(points, pose, self.focal), descriptors))
        return True

    def adopt(self, frame, boxes=()):
        """Nothing here is familiar, but we know where we turned to. Call it that."""
        self.tracked = self.add(*self.last, self.pose)
        if self.tracked:
            self.on_keyframe(frame, self.pose.copy(), boxes)
        return self.tracked

    def update(self, frame, boxes=(), guess=None, still=True):
        """guess is the commanded pose, used when the room cannot be recognised."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        points, descriptors = self.extract(gray, boxes)
        self.points, self.last = len(points), (points, descriptors)
        guess = self.pose if guess is None else np.asarray(guess, float)
        if not self.frames:
            self.tracked = still and self.add(points, descriptors, guess)     # a blurred first view matches nothing later
            if self.tracked:
                self.on_keyframe(frame, guess.copy(), boxes)
            self.pose = guess.copy()
            return self.tracked
        found = self.locate(points, descriptors, guess if not self.tracked else self.pose)
        self.tracked = found is not None
        if self.tracked:
            self.pose, self.inliers = found
            nearest = min(np.linalg.norm(k.pose - self.pose) for k in self.frames)
            if still and nearest > 8 and self.inliers >= 15:
                if self.add(points, descriptors, self.pose):
                    self.on_keyframe(frame, self.pose.copy(), boxes)
        else:
            self.pose, self.inliers = guess.copy(), 0
            self.matched = np.empty((0, 2))
        return self.tracked
