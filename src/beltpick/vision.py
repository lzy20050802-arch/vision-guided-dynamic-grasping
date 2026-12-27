"""Fixed-camera RGB sensing. No access to object poses, camera extrinsics or belt commands."""

from dataclasses import dataclass

import cv2
import numpy as np

from .settings import MARKS


@dataclass(frozen=True)
class Detection:
    t: float
    xy: np.ndarray
    color: str
    pixel: tuple[float, float]


def contours(mask):
    return cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]


def center(contour):
    m = cv2.moments(contour)
    return (m["m10"] / m["m00"], m["m01"] / m["m00"])


class Detector:
    def __init__(self, image):
        hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
        marks = cv2.inRange(hsv, (22, 186, 93), (39, 255, 255))
        pts = [center(c) for c in contours(marks) if cv2.contourArea(c) > 18]
        if len(pts) != 4:
            raise ValueError(f"Calibration needs four unoccluded yellow marks. Found {len(pts)}")
        pts.sort(key=lambda xy: xy[1])
        ordered = sorted(pts[:2]) + sorted(pts[2:], reverse=True)
        self.pixels = np.float32(ordered)
        self.H = cv2.getPerspectiveTransform(self.pixels, np.float32(MARKS))

    def detect(self, image, t):
        hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
        red = cv2.inRange(hsv, (0, 198, 115), (10, 255, 255)) | cv2.inRange(
            hsv, (171, 198, 115), (179, 255, 255)
        )
        blue = cv2.inRange(hsv, (101, 198, 115), (126, 255, 255))
        found = []
        kernel = np.ones((3, 3), np.uint8)
        for color, mask in (("red", red), ("blue", blue)):
            for c in contours(cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)):
                if cv2.contourArea(c) < 40:
                    continue
                # Reject clipped tags in metric space. A visible label is 36 mm square.
                metric = cv2.perspectiveTransform(c.astype(np.float32), self.H)
                size = np.ptp(metric[:, 0, :], axis=0)
                area = cv2.contourArea(metric)
                if area < 0.00094 or area > 0.00154 or min(size) < 0.029 or max(size) > 0.045:
                    continue
                xy = np.array(center(metric))
                if 0.38 <= xy[0] <= 0.59 and -0.28 <= xy[1] <= 0.22:
                    found.append((area, Detection(t, xy, color, center(c))))
        return max(found, key=lambda pair: pair[0])[1] if found else None


class Tracker:
    """Constant-velocity Kalman filter at acquisition time, with read-only extrapolation."""

    def __init__(self, sigma=0.0012, accel=0.09):
        self.R = np.eye(2) * sigma**2
        self.accel = accel
        self.x = np.zeros(4)
        self.P = np.diag([sigma**2] * 2 + [0.25**2] * 2)
        self.t = None
        self.count = 0

    def update(self, t, xy):
        if self.t is None:
            self.x[:2] = xy
        else:
            dt = t - self.t
            if dt <= 0:
                raise ValueError("Measurements must be strictly time ordered")
            F = np.eye(4)
            F[0, 2] = F[1, 3] = dt
            G = np.vstack((np.eye(2) * (0.5 * dt**2), np.eye(2) * dt))
            p = F @ self.P @ F.T + self.accel**2 * (G @ G.T)
            prior = F @ self.x
            K = np.linalg.solve(p[:2, :2] + self.R, p[:2, :]).T
            self.x = prior + K @ (xy - prior[:2])
            A = np.eye(4)
            A[:, :2] -= K
            self.P = A @ p @ A.T + K @ self.R @ K.T
        self.t = t
        self.count += 1

    def at(self, t):
        if self.t is None or t < self.t - 1e-8:
            raise ValueError("Extrapolation requires a prior sample")
        return self.x[:2] + self.x[2:] * (t - self.t)
