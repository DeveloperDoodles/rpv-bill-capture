"""
Image clean-up and Tesseract OCR.

Uses only Pillow (no OpenCV / numpy), which keeps the Windows install small.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image, ImageFilter, ImageOps

from .config import Settings, tesseract_path

# Tesseract options per field. --psm 7 = a single line of text.
FIELD_TESS_CONFIG = {
    # No whitelist: the box may hold the whole "PARTY NAME(AP37)" line and the brackets matter.
    "code": "--psm 7",
    "net": "--psm 7 -c tessedit_char_whitelist=0123456789.,",
    "inv_no": "--psm 7 -c tessedit_char_whitelist=L0123456789",
    "page_no": "--psm 7",
    "header": "--psm 6",  # a block of several lines
}


class TesseractMissing(RuntimeError):
    pass


@dataclass
class OcrResult:
    text: str
    confidence: float  # lowest word confidence, 0–100
    image: Image.Image  # the crop that was read (before clean-up), for the log / review window
    lines: list = field(default_factory=list)  # [[(word, confidence), ...], ...] per text line


def setup_tesseract(settings: Settings) -> str:
    import pytesseract
    path = tesseract_path(settings)
    if not path:
        raise TesseractMissing(
            "Tesseract OCR is not installed or could not be found.\n"
            "Install it to C:\\Program Files\\Tesseract-OCR\\ (see the install folder), "
            "or set \"tesseract_path\" in settings.json."
        )
    pytesseract.pytesseract.tesseract_cmd = path
    return path


def _otsu_threshold(gray: Image.Image) -> int:
    hist = gray.histogram()
    total = sum(hist)
    sum_all = sum(i * h for i, h in enumerate(hist))
    sum_bg = weight_bg = 0
    best_t, best_var = 0, -1.0
    for t in range(256):
        weight_bg += hist[t]
        if weight_bg == 0:
            continue
        weight_fg = total - weight_bg
        if weight_fg == 0:
            break
        sum_bg += t * hist[t]
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_all - sum_bg) / weight_fg
        var = weight_bg * weight_fg * (mean_bg - mean_fg) ** 2
        if var > best_var:
            best_var, best_t = var, t
    return best_t


def preprocess(img: Image.Image, settings: Settings) -> Image.Image:
    """Grayscale → upscale → sharpen → black/white. Dark-on-light output."""
    gray = ImageOps.grayscale(img)
    # Light text on a dark background reads badly; flip it.
    if _mean(gray) < 110:
        gray = ImageOps.invert(gray)
    f = float(settings.upscale_factor) if settings.upscale_factor else auto_scale(gray)
    if f > 1:
        gray = gray.resize((round(gray.width * f), round(gray.height * f)), Image.BICUBIC)
    if settings.sharpen:
        gray = gray.filter(ImageFilter.UnsharpMask(radius=3, percent=150, threshold=0))
    if settings.binarize:
        t = _otsu_threshold(gray)
        gray = gray.point(lambda p: 255 if p > t else 0)
    # A white border helps Tesseract with text touching the crop edge.
    return ImageOps.expand(gray, border=round(10 * max(f, 1)), fill=255)


TARGET_LINE_HEIGHT = 54  # px; tuned on real RPV crops (27px text → 2× scored best)


MAX_SCALE = 6.0  # for the small text of a zoomed-out bill


def text_line_height(gray: Image.Image) -> float:
    """Median height (px) of the rows of text in a dark-on-light image."""
    t = _otsu_threshold(gray)
    w, h = gray.size
    px = gray.point(lambda p: 1 if p <= t else 0).load()
    min_dark = max(1, w // 200)
    runs, run = [], 0
    for y in range(h):
        dark = sum(px[x, y] for x in range(0, w, 2)) >= min_dark
        if dark:
            run += 1
        elif run:
            runs.append(run)
            run = 0
    if run:
        runs.append(run)
    runs = [r for r in runs if r >= 4]  # ignore separator lines / specks
    if not runs:
        return 0.0
    runs.sort()
    return float(runs[len(runs) // 2])


def auto_scale(gray: Image.Image) -> float:
    """Upscale factor that brings the text to TARGET_LINE_HEIGHT (between 1× and MAX_SCALE)."""
    h = text_line_height(gray)
    if h <= 0:
        return 2.0
    return max(1.0, min(MAX_SCALE, round(TARGET_LINE_HEIGHT / h, 1)))


def isolate_line(img: Image.Image) -> tuple[Image.Image, bool, bool, bool]:
    """
    Keep only the complete line of text in the middle of a box drawn by hand.

    Ruled lines are removed, and so are slices of the neighbouring lines: they always run into the
    edge of the box, so all ink connected to the edge goes. If several complete lines remain, the one nearest the
    middle is kept. Returns the image unchanged when nothing sensible is left.

    Also tells whether the box cuts through this line on the left and on the right: a digit that
    touches the edge was removed, so what is left may look right but isn't complete. The last
    value: the line starts right at the left edge.
    """
    gray = ImageOps.grayscale(img)
    if _mean(gray) < 110:
        gray = ImageOps.invert(gray)
    w, h = gray.size
    if w < 8 or h < 6 or w * h > 400_000:
        return gray, False, False, False
    t = _otsu_threshold(gray)
    ink = bytearray(gray.point(lambda p: 1 if p <= t else 0).tobytes())
    out = bytearray(gray.tobytes())

    # Ruled lines first: on a zoomed-out bill they touch the tops of the letters, which would
    # otherwise be removed together with them.
    for y in range(h):
        if max(len(run) for run in bytes(ink[y * w:(y + 1) * w]).split(b"\0")) >= 0.35 * w:
            ink[y * w:(y + 1) * w] = bytes(3 if v else 0 for v in ink[y * w:(y + 1) * w])  # 3 = ruled line

    stack = [i for i in range(w) if ink[i]] + [(h - 1) * w + i for i in range(w) if ink[(h - 1) * w + i]]
    stack += [y * w for y in range(h) if ink[y * w]] + [y * w + w - 1 for y in range(h) if ink[y * w + w - 1]]
    while stack:
        i = stack.pop()
        if ink[i] != 1:
            continue
        ink[i] = 2  # connected to the edge
        x, y = i % w, i // w
        for ny in range(max(0, y - 1), min(h, y + 2)):
            for nx in range(max(0, x - 1), min(w, x + 2)):
                j = ny * w + nx
                if ink[j] == 1:
                    stack.append(j)

    rows = [sum(1 for v in ink[y * w:(y + 1) * w] if v == 1) for y in range(h)]
    bands, start = [], None
    for y in range(h + 1):
        inked = y < h and rows[y] > 0
        if inked and start is None:
            start = y
        elif not inked and start is not None:
            bands.append((start, y))
            start = None
    if not bands:
        return gray, False, False, False
    tallest = max(b - a for a, b in bands)
    if tallest < 5:
        return gray, False, False, False
    a, b = min((bd for bd in bands if bd[1] - bd[0] >= 0.6 * tallest), key=lambda bd: abs((bd[0] + bd[1]) / 2 - h / 2))

    # White out the removed ink (and its soft edge), then crop to the kept line.
    for y in range(h):
        for x in range(w):
            if ink[y * w + x] > 1:
                for ny in range(max(0, y - 1), min(h, y + 2)):
                    for nx in range(max(0, x - 1), min(w, x + 2)):
                        if ink[ny * w + nx] != 1:
                            out[ny * w + nx] = 255
    clean = Image.frombytes("L", (w, h), bytes(out))
    cols = [x for x in range(w) if any(ink[y * w + x] == 1 for y in range(a, b))]
    near = 0.6 * (b - a)  # removed ink right beside what was kept
    gone = [x for x in range(w) if sum(ink[y * w + x] == 2 for y in range(a, b)) >= 2]
    left = any(cols[0] - near <= x < cols[0] for x in gone)
    right = any(cols[-1] < x <= cols[-1] + near for x in gone)
    # An amount has free space on its left. Without it, a digit may have ended exactly at the edge.
    tight = cols[0] < 0.35 * (b - a)
    pad = max(2, (b - a) // 4)
    top, bottom = max(0, a - 1), min(h, b + 1)
    line = clean.crop((max(0, cols[0] - pad), top, min(w, cols[-1] + 1 + pad), bottom))
    return ImageOps.expand(line, border=pad, fill=255), left, right, tight


def _mean(gray: Image.Image) -> float:
    hist = gray.histogram()
    n = sum(hist) or 1
    return sum(i * h for i, h in enumerate(hist)) / n


def read(img: Image.Image, kind: str, settings: Settings, isolate: bool = False) -> OcrResult:
    """OCR one crop. `kind` is 'code', 'net', 'inv_no', 'page_no' or 'header'."""
    import pytesseract

    processed = preprocess(isolate_line(img)[0] if isolate else img, settings)
    data = pytesseract.image_to_data(
        processed,
        config=FIELD_TESS_CONFIG.get(kind, "--psm 7"),
        output_type=pytesseract.Output.DICT,
    )

    grouped: dict[tuple, list[tuple[str, float]]] = {}
    for i, word in enumerate(data["text"]):
        word = (word or "").strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:  # -1 = layout box, not a word
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        grouped.setdefault(key, []).append((word, conf))

    lines = [ws for _, ws in sorted(grouped.items())]
    text = "\n".join(" ".join(w for w, _ in ws) for ws in lines)
    confs = [c for ws in lines for _, c in ws]
    confidence = min(confs) if confs else 0.0
    return OcrResult(text=text, confidence=confidence, image=img, lines=lines)
