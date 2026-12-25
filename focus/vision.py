"""Local keyframe registration for a fixed-base camera. Units are preview pixels."""
import cv2
import numpy as np


def features(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.ORB_create(nfeatures=1400).detectAndCompute(gray, None)


def displacement(home, current):
    a, src = home
    b, dst = current
    if src is None or dst is None or len(dst) < 2:
        return None
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(src, dst, k=2)
    good = [m for m, n in pairs if m.distance < .72 * n.distance]
    if len(good) < 20:
        return None
    x = np.float32([a[m.queryIdx].pt for m in good])
    y = np.float32([b[m.trainIdx].pt for m in good])
    matrix, mask = cv2.estimateAffinePartial2D(x, y, ransacReprojThreshold=4)
    if matrix is None or mask.sum() < max(16, .45 * len(good)):
        return None
    keep = mask.ravel().astype(bool)
    return np.median((y - x)[keep], axis=0)
