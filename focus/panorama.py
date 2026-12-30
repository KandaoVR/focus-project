"""The room map as a picture. Yaw runs across, pitch runs down, the same scale for both."""
import cv2
import numpy as np

from .slam import CENTER, bearing, rotation

SCALE = 9  # pixels per degree


class Panorama:
    """Stitched from keyframes only. People are left out wherever another view saw past them."""

    def __init__(self, yaw=165, pitch=90):
        self.yaw, self.pitch = yaw, pitch
        h, w = 2*pitch*SCALE, 2*yaw*SCALE
        self.sum, self.weight = np.zeros((h, w, 3), np.float32), np.zeros((h, w), np.float32)
        self.image = np.zeros((h, w, 3), np.uint8)
        self.box = None                # yaw0, pitch0, yaw1, pitch1 seen so far

    def region(self, pose, focal):
        """Canvas slices one view can touch, and where each pixel falls in that view."""
        # A tilted view spans more longitude, especially near the poles.
        tilt = np.radians(pose[1])
        nearest = focal*np.cos(tilt) - CENTER[1]*abs(np.sin(tilt))
        a = np.degrees(np.arctan2(CENTER[0], nearest)) if nearest > 0 else 180.
        b = np.degrees(np.arctan(np.linalg.norm(CENTER) / focal))
        left, right = pose[0]-a, pose[0]+a
        if left < -180 or right > 180 or nearest <= 0:
            left, right = -self.yaw, self.yaw
        x0, x1 = np.clip([np.floor((left+self.yaw)*SCALE), np.ceil((right+self.yaw)*SCALE)+1], 0, self.weight.shape[1]).astype(int)
        y0, y1 = np.clip([(pose[1]-b+self.pitch)*SCALE, (pose[1]+b+self.pitch)*SCALE], 0, self.weight.shape[0]).astype(int)
        yaw = np.radians(np.arange(x0, x1) / SCALE - self.yaw)[None, :]
        pitch = np.radians(np.arange(y0, y1) / SCALE - self.pitch)[:, None]
        world = np.stack([np.sin(yaw)*np.cos(pitch), np.sin(pitch)*np.ones_like(yaw), np.cos(yaw)*np.cos(pitch)], -1)
        d = (world @ rotation(*pose)).astype(np.float32)
        z = np.maximum(d[..., 2], .05)
        u, v = (d[..., i]/z*focal + CENTER[i] for i in (0, 1))
        u[d[..., 2] <= 0] = -1
        return (slice(y0, y1), slice(x0, x1)), u.astype(np.float32), v.astype(np.float32)

    def add(self, frame, pose, focal, boxes=()):
        where, u, v = self.region(pose, focal)
        if not u.size:
            return
        # Prefer the middle of each view. The high power keeps seams narrow.
        edge = np.minimum(np.minimum(u, 639-u)/320, np.minimum(v, 359-v)/180)
        w = np.where(edge > 0, np.clip(edge, .01, 1)**4, 0).astype(np.float32)
        for x, y, bw, bh in boxes:
            w[(u > x-.7*bw) & (u < x+1.7*bw) & (v > y-.5*bh)] *= 1e-6
        self.sum[where] += cv2.remap(frame, u, v, cv2.INTER_LINEAR).astype(np.float32) * w[..., None]
        self.weight[where] += w
        image = self.image.copy()      # the panel thread may be reading the old one
        total = self.weight[where][..., None]
        image[where] = np.where(total > 0, self.sum[where] / np.maximum(total, 1e-20), 0)
        self.image = image
        ys, xs = np.nonzero(w)
        if len(xs):
            seen = np.array([(where[1].start+xs.min())/SCALE-self.yaw, (where[0].start+ys.min())/SCALE-self.pitch,
                             (where[1].start+xs.max())/SCALE-self.yaw, (where[0].start+ys.max())/SCALE-self.pitch])
            self.box = seen if self.box is None else np.r_[np.minimum(self.box[:2], seen[:2]),
                                                           np.maximum(self.box[2:], seen[2:])]

    def render(self, box, frame=None, pose=None, focal=None, matched=()):
        """Memory dimmed, the live view in full colour where it really is."""
        out = cv2.convertScaleAbs(self.image, alpha=.42)
        if frame is not None:
            where, u, v = self.region(pose, focal)
            inside = (u >= 0) & (u <= 639) & (v >= 0) & (v <= 359)
            live = cv2.remap(frame, u, v, cv2.INTER_LINEAR)
            out[where][inside] = live[inside]
            outline, _ = cv2.findContours(inside.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            cv2.drawContours(out[where], outline, -1, (90, 255, 185), 2, cv2.LINE_AA)
            for p in matched:
                a, b = bearing(p, pose, focal)
                cv2.circle(out, (int((a+self.yaw)*SCALE), int((b+self.pitch)*SCALE)), 2, (90, 255, 185), -1, cv2.LINE_AA)
        x0, y0, x1, y1 = (np.array(box) + [self.yaw, self.pitch]*2) * SCALE
        return out[int(y0):int(y1), int(x0):int(x1)]
