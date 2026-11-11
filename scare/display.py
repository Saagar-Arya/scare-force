"""Debug window: every camera side by side, each with its detection boxes, and a status bar for the
outputs underneath.

Triggering detections are drawn red, everything else green. Only one camera streams at a time, so
the others show their last frame, dimmed, with its age in the header.
Two sliders above the feeds set the trigger's min confidence and confirm frames live.
"""

import cv2
import numpy as np

from .detector import Detection

WINDOW = "Scare Force"
HEAD_H = 26
BAR_H = 56
GAP = 4
MAX_W = 1900   # the monitor is 1920 wide; wider (e.g. 853 + 640 + 853) gets scaled down to fit
FONT = cv2.FONT_HERSHEY_SIMPLEX
GREEN, RED, WHITE, GRAY, YELLOW = (0, 200, 0), (0, 0, 255), (255, 255, 255), (150, 150, 150), (0, 220, 255)


def draw_box(img: np.ndarray, det: Detection, color: tuple) -> None:
    x1, y1, x2, y2 = det.box
    cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
    text = f"{det.label} {det.confidence:.2f}"
    (tw, th), _ = cv2.getTextSize(text, FONT, 0.5, 1)
    ty = max(y1, th + 4)
    cv2.rectangle(img, (x1, ty - th - 4), (x1 + tw + 4, ty), color, -1)
    cv2.putText(img, text, (x1 + 2, ty - 3), FONT, 0.5, WHITE, 1, cv2.LINE_AA)


def draw_feed(title: str, frame: np.ndarray | None, detections: list[Detection],
              triggers: list[Detection], live: bool, size: tuple[int, int]) -> np.ndarray:
    """One camera: header line over its frame (black if it has none yet), dimmed unless live."""
    w, h = size
    if frame is None:
        img = np.zeros((h, w, 3), np.uint8)
    else:
        img = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        for det in detections:
            draw_box(img, det, RED if det in triggers else GREEN)
        if not live:
            img = cv2.convertScaleAbs(img, alpha=0.6)
    head = np.zeros((HEAD_H, w, 3), np.uint8)
    cv2.putText(head, title, (8, 18), FONT, 0.55, YELLOW if live else GRAY, 1, cv2.LINE_AA)
    return np.vstack([head, img])


def show(feeds: list[tuple[str, np.ndarray | None, list[Detection], list[Detection], bool,
                         tuple[int, int]]],
         status: list[tuple[str, str, bool]], line2: str) -> bool:
    """Draw and show one frame. feeds = [(title, frame or None, detections, triggers, live,
    (w, h) of that camera's frames), ...], left to right; status = [(name, value, active), ...].
    Every feed keeps its own aspect (16:9 Camera Module 3 Wide, 4:3 IMX219-160), scaled to the
    tallest one's height. Returns False on q/Esc."""
    h = max(f[5][1] for f in feeds)
    cols = []
    for title, frame, dets, triggers, live, (fw, fh) in feeds:
        img = draw_feed(title, frame, dets, triggers, live, (fw, fh))
        if fh != h:
            body = cv2.resize(img[HEAD_H:], (round(fw * h / fh), h), interpolation=cv2.INTER_LINEAR)
            img = np.vstack([np.zeros((HEAD_H, body.shape[1], 3), np.uint8), body])
            cv2.putText(img, title, (8, 18), FONT, 0.55, YELLOW if live else GRAY, 1, cv2.LINE_AA)
        cols += [img, np.full((HEAD_H + h, GAP, 3), 60, np.uint8)]
    img = np.hstack(cols[:-1])

    bar = np.zeros((BAR_H, img.shape[1], 3), np.uint8)
    x = 8
    for name, value, active in status:
        text = f"{name}: {value}"
        cv2.putText(bar, text, (x, 22), FONT, 0.55, YELLOW if active else GRAY, 1, cv2.LINE_AA)
        x += cv2.getTextSize(text, FONT, 0.55, 1)[0][0] + 20
    cv2.putText(bar, line2, (8, 46), FONT, 0.5, WHITE, 1, cv2.LINE_AA)

    out = np.vstack([img, bar])
    if out.shape[1] > MAX_W:
        out = cv2.resize(out, (MAX_W, round(out.shape[0] * MAX_W / out.shape[1])),
                         interpolation=cv2.INTER_AREA)
    cv2.imshow(WINDOW, out)
    return cv2.waitKey(1) & 0xFF not in (ord("q"), 27)


CONF_BAR = "min confidence %"
FRAMES_BAR = "confirm frames"
CONF_MIN, CONF_MAX = 5, 95
FRAMES_MAX = 15


def add_controls(conf: float, frames: int) -> None:
    """Sliders above the feeds for the trigger's min confidence (percent) and confirm frames."""
    cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE | cv2.WINDOW_GUI_NORMAL)
    cv2.createTrackbar(CONF_BAR, WINDOW, min(max(round(conf * 100), CONF_MIN), CONF_MAX),
                       CONF_MAX, lambda _: None)
    cv2.setTrackbarMin(CONF_BAR, WINDOW, CONF_MIN)
    cv2.createTrackbar(FRAMES_BAR, WINDOW, min(max(frames, 1), FRAMES_MAX), FRAMES_MAX,
                       lambda _: None)
    cv2.setTrackbarMin(FRAMES_BAR, WINDOW, 1)


def read_controls() -> tuple[float, int]:
    """The sliders now: (min confidence 0-1, confirm frames >= 1)."""
    conf = min(max(cv2.getTrackbarPos(CONF_BAR, WINDOW), CONF_MIN), CONF_MAX)
    frames = max(cv2.getTrackbarPos(FRAMES_BAR, WINDOW), 1)
    return conf / 100, frames


def close() -> None:
    cv2.destroyAllWindows()
