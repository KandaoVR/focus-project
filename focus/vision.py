"""Local keyframe registration for a fixed-base camera. Units are preview pixels."""
import cv2
import numpy as np


def features(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.ORB_create(nfeatures=1400).detectAndCompute(gray, None)


def background(frame, face=None):
    """Match the room at detector resolution, excluding head and torso at home."""
    gray = cv2.cvtColor(cv2.resize(frame, (640, 360)), cv2.COLOR_BGR2GRAY)
    mask = None
    if face is not None:
        x, y, w, h = face[:4]
        mask = np.full_like(gray, 255)
        cv2.rectangle(mask, (int(x - .4*w), int(y - .5*h)), (int(x + 1.4*w), 360), 0, -1)
    return cv2.SIFT_create(nfeatures=800, contrastThreshold=.018).detectAndCompute(gray, mask)


def registration(home, current):
    a, src = home
    b, dst = current
    if src is None or dst is None or len(dst) < 2:
        return None
    sift = src.dtype == np.float32
    matcher = cv2.BFMatcher(cv2.NORM_L2 if sift else cv2.NORM_HAMMING)
    pairs = matcher.knnMatch(src, dst, k=2)
    good = [m for m, n in pairs if m.distance < .72 * n.distance]
    if len(good) < 20:
        return None
    x = np.float32([a[m.queryIdx].pt for m in good])
    y = np.float32([b[m.trainIdx].pt for m in good])
    if sift:
        matrix, mask = cv2.findHomography(x, y, cv2.RANSAC, 3)
    else:
        matrix, mask = cv2.estimateAffinePartial2D(x, y, ransacReprojThreshold=4)
    if matrix is None or mask.sum() < max(16, .45 * len(good)):
        return None
    keep = mask.ravel().astype(bool)
    return matrix, np.median((y - x)[keep], axis=0)


def displacement(home, current):
    result = registration(home, current)
    return None if result is None else result[1]
