import json
import logging
import math
import re
from datetime import date
from io import BytesIO
from itertools import product
from pathlib import Path
from random import choice
import requests

from flask import jsonify, request, current_app
from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFont, ImageOps
from PIL.IptcImagePlugin import getiptcinfo

from blueprints.plugin import plugin_bp
from plugins.base_plugin.base_plugin import BasePlugin
from utils.http_client import get_http_session
from utils.image_utils import pad_image_blur, apply_image_enhancement

logger = logging.getLogger(__name__)

FONT_PATH = Path(__file__).parent / "OpenSans-VariableFont_wdth,wght.ttf"
LUT_FILE = Path(__file__).parent / "lut.json"
CURSOR_FILE = Path(__file__).parent / "asset_cursor.json"
INK_NAMES = ("black", "white", "yellow", "red", "blue", "green")
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
# Height of the location and date text, relative to the shorter side of the image
TEXT_SIZES = {"small": 0.033, "medium": 0.045, "large": 0.06}
DATE_FORMATS = {
    "dmy": "%d.%m.%Y",
    "mdy": "%m/%d/%Y",
    "iso": "%Y-%m-%d",
    "long": "%-d %B %Y",
    "month": "%B %Y",
    "year": "%Y",
}
ENHANCEMENTS = ("saturation", "brightness", "contrast", "sharpness")

# The Spectra 6 palettes of Pimoroni's Inky driver, in the order of INK_NAMES.
# The driver blends them according to InkyPi's "Inky saturation" setting.
PURE_INKS = ((0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0), (0, 0, 255), (0, 255, 0))
MEASURED_INKS = ((0, 0, 0), (161, 164, 165), (208, 190, 71), (156, 72, 75), (61, 59, 94), (58, 91, 70))

CAPTION_PATTERN = re.compile(r"\[([^\]]+)\]")

def normalize_base_url(raw: str | None) -> str:
    v = (raw or "").strip()
    if not v:
        return ""
    v = v.rstrip("/")
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", v):
        return v
    return "http://" + v

def parse_filters(settings: dict) -> list[list[tuple[str, str]]]:
    """
    Return the photo selection as groups of (type, name) conditions.

    A photo is selected if it meets every condition of at least one group.
    """
    raw = settings.get("filters")
    if raw:
        try:
            groups = [[(c["type"], c["name"].strip()) for c in group] for group in json.loads(raw)]
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            raise RuntimeError("Invalid photo selection, please save the settings again.") from e
    else:
        # Settings saved before conditions could be combined freely
        base = [("album", (settings.get("album") or "").strip()), ("tag", (settings.get("tagFilter") or "").strip())]
        people = [("person", n.strip()) for n in (settings.get("personFilter") or "").splitlines() if n.strip()]
        if people and settings.get("personMatch") != "all":
            groups = [base + [person] for person in people]
        else:
            groups = [base + people]

    if any(kind not in ("album", "tag", "person") for group in groups for kind, _ in group):
        raise RuntimeError("Invalid photo selection, please save the settings again.")

    # Drop blank and repeated conditions, then groups left with none
    groups = [list(dict.fromkeys(c for c in group if c[1])) for group in groups]
    return [group for group in groups if group]

def describe_filters(filters: list[list[tuple[str, str]]]) -> str:
    return " or ".join("(" + " and ".join(f"{kind} '{name}'" for kind, name in group) + ")" for group in filters)

def matches_orientation(asset: dict, orientation: str) -> bool:
    """Whether a photo is "landscape" or "portrait" as displayed. Square photos match both."""
    width, height = asset.get("width"), asset.get("height")
    if not (width and height):
        # Older Immich versions only report the size before EXIF rotation
        exif = asset.get("exifInfo") or {}
        width, height = exif.get("exifImageWidth"), exif.get("exifImageHeight")
        if not (width and height):
            return False
        if str(exif.get("orientation")) in ("5", "6", "7", "8"):
            width, height = height, width
    return width >= height if orientation == "landscape" else height >= width

def fetch_people(session, base_url: str, headers: dict, timeout: int = 10) -> list[dict]:
    """Return all visible people (recognized faces) known to Immich."""
    people: list[dict] = []
    page = 1
    while True:
        r = session.get(
            f"{base_url}/api/people",
            params={"page": page, "size": 1000},
            headers=headers,
            timeout=timeout
        )
        r.raise_for_status()
        data = r.json() or {}
        people.extend(data.get("people") or [])
        if not data.get("hasNextPage"):
            return people
        page += 1

def load_lut_list() -> list[dict]:
    """Load LUT entries from lut.json."""
    try:
        if LUT_FILE.exists():
            with LUT_FILE.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as e:
        logger.error(f"Failed to load lut.json: {e}")
    return []

def find_lut_by_name(lut_name: str) -> dict | None:
    """Find a LUT entry by its lut_name."""
    if not lut_name:
        return None
    for entry in load_lut_list():
        if entry.get("lut_name") == lut_name:
            return entry
    return None

def load_cursors() -> dict:
    """Load the last shown position for each photo selection."""
    try:
        if CURSOR_FILE.exists():
            with CURSOR_FILE.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.error(f"Failed to load {CURSOR_FILE.name}: {e}")
    return {}

def next_in_order(assets: list[dict], cursor_key: str) -> dict:
    """Step through assets by date taken, wrapping around at the end."""
    def position(asset: dict) -> list[str]:
        return [asset.get("localDateTime") or asset.get("fileCreatedAt") or "", asset["id"]]

    ordered = sorted(assets, key=position)
    cursors = load_cursors()
    last = cursors.get(cursor_key)

    # Compare positions rather than looking up the last ID, so that we carry
    # on from the same place even if that photo has since been removed.
    selected = next((a for a in ordered if last and position(a) > last), ordered[0])

    cursors[cursor_key] = position(selected)
    try:
        with CURSOR_FILE.open("w", encoding="utf-8") as f:
            json.dump(cursors, f)
    except Exception as e:
        logger.error(f"Failed to save {CURSOR_FILE.name}: {e}")
    return selected

def apply_channel_adjust(img: Image.Image, channel_adjust: dict) -> Image.Image:
    """Apply per-channel brightness multipliers (R/G/B)."""
    if img.mode != "RGB":
        img = img.convert("RGB")

    r, g, b = img.split()

    red_mult = channel_adjust.get("red", 1.0)
    green_mult = channel_adjust.get("green", 1.0)
    blue_mult = channel_adjust.get("blue", 1.0)

    if red_mult != 1.0:
        r = ImageEnhance.Brightness(r).enhance(red_mult)
    if green_mult != 1.0:
        g = ImageEnhance.Brightness(g).enhance(green_mult)
    if blue_mult != 1.0:
        b = ImageEnhance.Brightness(b).enhance(blue_mult)

    return Image.merge("RGB", (r, g, b))

def apply_auto_tone(img: Image.Image, strength: float) -> Image.Image:
    """Stretch a photo to the full tonal range and even out its exposure."""
    img = img.convert("RGB")
    sample = img.convert("L")
    sample.thumbnail((256, 256))
    levels = sorted(sample.tobytes())

    # Ignore the extreme 0.5%, and limit the stretch so that photos which are
    # meant to be dark, bright or hazy aren't distorted
    low = min(levels[int(len(levels) * 0.005)], 40)
    high = max(levels[int((len(levels) - 1) * 0.995)], 190)
    median = (levels[len(levels) // 2] - low) / (high - low)
    median = min(max(median, 0.05), 0.95)

    # The gamma that would bring the median to a mid-tone, within reason
    gamma = min(max(math.log(0.45) / math.log(median), 0.6), 1.3)
    gamma = 1 + (gamma - 1) * strength

    curve = [round(255 * min(max((v - low) / (high - low), 0), 1) ** gamma) for v in range(256)]
    return img.point(curve * 3)

def get_driver_inks(device_config) -> dict[str, tuple[int, int, int]]:
    """Return the exact RGB value that the display driver uses for each ink."""
    saturation = 0.0
    if device_config.get_config("display_type", default="inky") == "inky":
        image_settings = device_config.get_config("image_settings") or {}
        saturation = float(image_settings.get("inky_saturation", 0.5))
    # Computed just like in the driver, as the values have to match exactly
    return {
        name: tuple(int(m * saturation + p * (1.0 - saturation)) for m, p in zip(measured, pure))
        for name, measured, pure in zip(INK_NAMES, MEASURED_INKS, PURE_INKS)
    }

def apply_palette_quantize(img: Image.Image, lut: dict, driver_inks: dict) -> Image.Image:
    """
    Dither an image to the preset's palette using Floyd-Steinberg dithering.

    The preset's palette says how the inks look. The result uses the driver's
    own values for these inks instead, so that the driver doesn't dither again.
    """
    img = img.convert("RGB")

    # Several inks may share a color in the preset, the first one is used
    inks: dict[tuple, str] = {}
    for name in INK_NAMES:
        rgb = lut["palette"].get(name)
        if rgb and len(rgb) == 3:
            inks.setdefault(tuple(rgb), name)
    if not inks:
        logger.warning("No valid palette colors found, skipping quantization.")
        return img

    # Pre-process: boost contrast and saturation for better palette mapping
    if lut.get("boost", True):
        img = ImageEnhance.Contrast(img).enhance(1.2)
        img = ImageEnhance.Color(img).enhance(1.3)

    # Map white to the panel's white, so that highlights keep their detail
    if lut.get("compress") and "white" in lut["palette"]:
        img = img.point([round(v * white / 255) for white in lut["palette"]["white"] for v in range(256)])

    # Fill up the palette with a repeated color, so that no others can be picked
    names = list(inks.values())
    names += names[:1] * (256 - len(names))
    colors = list(inks) + list(inks)[:1] * (256 - len(inks))

    palette_img = Image.new("P", (1, 1))
    palette_img.putpalette([c for rgb in colors for c in rgb])
    img = img.quantize(palette=palette_img, dither=Image.Dither.FLOYDSTEINBERG)
    img.putpalette([c for name in names for c in driver_inks[name]])
    return img.convert("RGB")

def extract_iptc_caption_from_bytes(data: bytes) -> str | None:
    try:
        with Image.open(BytesIO(data)) as img:
            iptc = getiptcinfo(img)
            if not iptc:
                return None
            raw = iptc.get((2, 120))
            if not raw:
                return None
            text = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else str(raw)
            if text.strip().lower() == "none":
                return None
            match = CAPTION_PATTERN.search(text)
            if match:
                return match.group(1).strip()
    except Exception as e:
        logger.warning(f"Failed to extract IPTC caption: {e}")
    return None

def draw_caption(img: Image.Image, caption: str) -> Image.Image:
    font_size = max(12, int(img.height * 0.06))
    try:
        font = ImageFont.truetype(str(FONT_PATH), font_size)
        font.set_variation_by_axes([600, 100])
    except Exception as e:
        logger.warning(f"Could not load Open-Sans font, falling back to default: {e}")
        font = ImageFont.load_default()

    draw = ImageDraw.Draw(img, "RGBA")

    x_padding = int(img.size[0] * 0.04)
    y_padding = int(img.size[0] * 0.02)
    bbox = draw.textbbox((0, 0), caption, font=font)
    text_h = bbox[3] - bbox[1]

    x = x_padding
    y = img.size[1] - text_h - y_padding * 2

    # Black outline (1px)
    outline = 1
    # Black outline (4 cardinal directions only)
    for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        draw.text((x + dx, y + dy), caption, font=font, fill=(0, 0, 0, 255))

    # White fill
    draw.text((x, y), caption, font=font, fill=(255, 255, 255, 255))

    return img

def format_location(exif: dict) -> list[str]:
    """Return the ways to write where a photo was taken, longest first."""
    city, state, country = ((exif.get(k) or "").strip() for k in ("city", "state", "country"))
    place = city or state
    if place and country and place != country:
        return [f"{place}, {country}", place]
    return [place or country] if place or country else []

def get_date_taken(asset: dict) -> date | None:
    """Return the day a photo was taken, in the time zone where it was taken."""
    # Immich stores the local time as if it were UTC, so it must not be converted
    raw = asset.get("localDateTime") or asset.get("fileCreatedAt") or ""
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None

def draw_corner_text(img: Image.Image, lines: list[list[str]], corner: str, scale: float) -> Image.Image:
    """
    Write lines of text into a corner of the image.

    Each line is a list of alternatives, of which the first that fits is used.
    """
    img = img.convert("RGB")
    draw = ImageDraw.Draw(img)
    # Smooth edges would turn into colored specks on e-paper
    draw.fontmode = "1"

    size = max(12, round(min(img.size) * scale))
    margin = round(size * 0.8)
    try:
        font = ImageFont.truetype(str(FONT_PATH), size)
        font.set_variation_by_axes([600, 100])
    except Exception as e:
        logger.warning(f"Could not load Open-Sans font, falling back to default: {e}")
        font = ImageFont.load_default(size)

    texts = []
    for options in lines:
        text = next((t for t in options if draw.textlength(t, font=font) <= img.width - 2 * margin), None)
        if text:
            texts.append(text)
        else:
            logger.warning(f"Text {options[0]!r} is too long to be shown.")

    vertical, horizontal = corner.split("-")
    x = margin if horizontal == "left" else img.width - margin
    # Anchored at the letters' ascender or descender, so nothing is cut off
    anchor = ("l" if horizontal == "left" else "r") + ("a" if vertical == "top" else "d")
    for i, text in enumerate(texts):
        if vertical == "top":
            y = margin + round(i * size * 1.4)
        else:
            y = img.height - margin - round((len(texts) - 1 - i) * size * 1.4)
        draw.text((x, y), text, font=font, anchor=anchor, fill="white", stroke_width=2, stroke_fill="black")
    return img

@plugin_bp.route("/plugin/<plugin_id>/immich_albums", methods=["GET"])
def immich_albums(plugin_id):
    device_config = current_app.config["DEVICE_CONFIG"]

    base_url = normalize_base_url(request.args.get("base_url"))
    if not base_url:
        return jsonify({"ok": False, "error": "Please enter a valid Immich Base URL."}), 400

    key = device_config.load_env_key("IMMICH_KEY")
    if not key:
        return jsonify({"ok": False, "error": "Immich API Key not configured."}), 500

    sess = requests.Session()
    try:
        r = sess.get(
            f"{base_url}/api/albums",
            headers={"x-api-key": key},
            timeout=5
        )
    except (requests.exceptions.SSLError,
            requests.exceptions.MissingSchema,
            requests.exceptions.InvalidSchema,
            requests.exceptions.InvalidURL,
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout):
        return jsonify({"ok": False, "error": "Please enter a valid Immich Base URL."}), 400

    if r.status_code in (401, 403):
        return jsonify({"ok": False, "error": "Unauthorized (bad Immich API Key)."}), r.status_code
    if r.status_code == 404:
        return jsonify({"ok": False, "error": "Please enter a valid Immich Base URL."}), 404
    if r.status_code != 200:
        return jsonify({"ok": False, "error": "Failed to retrieve Immich albums."}), 502

    albums = r.json() or []
    out = []
    for a in albums:
        album_id = a.get("id")
        name = a.get("albumName")
        if album_id and name:
            out.append({"id": album_id, "name": name})

    out.sort(key=lambda x: x["name"].lower())
    return jsonify({"ok": True, "albums": out})

@plugin_bp.route("/plugin/<plugin_id>/immich_tags", methods=["GET"])
def immich_tags(plugin_id):
    device_config = current_app.config["DEVICE_CONFIG"]

    base_url = normalize_base_url(request.args.get("base_url"))
    if not base_url:
        return jsonify({"ok": False, "error": "Please enter a valid Immich Base URL."}), 400

    key = device_config.load_env_key("IMMICH_KEY")
    if not key:
        return jsonify({"ok": False, "error": "Immich API Key not configured."}), 500

    sess = requests.Session()
    try:
        r = sess.get(
            f"{base_url}/api/tags",
            headers={"x-api-key": key},
            timeout=5
        )
    except (requests.exceptions.SSLError,
            requests.exceptions.MissingSchema,
            requests.exceptions.InvalidSchema,
            requests.exceptions.InvalidURL,
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout):
        return jsonify({"ok": False, "error": "Please enter a valid Immich Base URL."}), 400

    if r.status_code in (401, 403):
        return jsonify({"ok": False, "error": "Unauthorized (bad Immich API Key)."}), r.status_code
    if r.status_code == 404:
        return jsonify({"ok": False, "error": "Please enter a valid Immich Base URL."}), 404
    if r.status_code != 200:
        return jsonify({"ok": False, "error": "Failed to retrieve Immich tags."}), 502

    tags = r.json() or []
    out = sorted({
        (t.get("name") or t.get("value") or "").strip()
        for t in tags
        if (t.get("name") or t.get("value") or "").strip()
    })
    return jsonify({"ok": True, "tags": out})

@plugin_bp.route("/plugin/<plugin_id>/immich_people", methods=["GET"])
def immich_people(plugin_id):
    device_config = current_app.config["DEVICE_CONFIG"]

    base_url = normalize_base_url(request.args.get("base_url"))
    if not base_url:
        return jsonify({"ok": False, "error": "Please enter a valid Immich Base URL."}), 400

    key = device_config.load_env_key("IMMICH_KEY")
    if not key:
        return jsonify({"ok": False, "error": "Immich API Key not configured."}), 500

    try:
        people = fetch_people(requests.Session(), base_url, {"x-api-key": key}, timeout=5)
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code
        if status in (401, 403):
            return jsonify({"ok": False, "error": "Immich API Key needs the person.read permission."}), status
        return jsonify({"ok": False, "error": "Failed to retrieve Immich people."}), 502
    except requests.exceptions.RequestException:
        return jsonify({"ok": False, "error": "Failed to retrieve Immich people."}), 502

    # Faces that haven't been named in Immich can't be selected by name
    names = {(p.get("name") or "").strip() for p in people} - {""}
    return jsonify({"ok": True, "people": sorted(names, key=str.lower)})

class ImmichProvider:
    def __init__(self, base_url: str, key: str, image_loader):
        self.base_url = normalize_base_url(base_url)
        self.key = key
        self.headers = {"x-api-key": self.key}
        self.image_loader = image_loader
        self.session = get_http_session()

    def get_named_ids(self, kind: str) -> dict[str, list[str]]:
        """Map each case-folded album, tag or person name to its IDs (names need not be unique)."""
        if kind == "person":
            items, name_keys = fetch_people(self.session, self.base_url, self.headers), ("name",)
        else:
            r = self.session.get(f"{self.base_url}/api/{kind}s", headers=self.headers, timeout=10)
            r.raise_for_status()
            items, name_keys = r.json() or [], ("albumName",) if kind == "album" else ("name", "value")

        ids: dict[str, list[str]] = {}
        for item in items:
            for name in {(item.get(key) or "").strip().casefold() for key in name_keys} - {""}:
                ids.setdefault(name, []).append(item["id"])
        return ids

    def get_assets(self, conditions: list[tuple[str, str]], with_exif: bool = False) -> list[dict]:
        """Get all images matching every given (type, ID) condition."""
        body = {"type": "IMAGE", "size": 1000}
        # Immich only returns assets that match *all* IDs in these lists
        for kind, item_id in dict.fromkeys(conditions):
            body.setdefault(f"{kind}Ids", []).append(item_id)
        if with_exif:
            body["withExif"] = True

        all_items: list[dict] = []
        page = 1

        while True:
            r = self.session.post(
                f"{self.base_url}/api/search/metadata",
                json={**body, "page": page},
                headers=self.headers,
                timeout=20
            )
            r.raise_for_status()
            page_items = (r.json() or {}).get("assets", {}).get("items", []) or []
            if not page_items:
                return all_items
            all_items.extend(page_items)
            page += 1

    def find_assets(self, filters: list[list[tuple[str, str]]], with_exif: bool = False) -> list[dict]:
        """Get all images that meet every condition of at least one group."""
        ids = {kind: self.get_named_ids(kind) for kind in {kind for group in filters for kind, _ in group}}

        assets: dict[str, dict] = {}
        for group in filters:
            options = []
            for kind, name in group:
                matches = ids[kind].get(name.casefold(), [])
                if not matches:
                    logger.warning(f"{kind.capitalize()} '{name}' not found in Immich, skipping {describe_filters([group])}.")
                options.append([(kind, item_id) for item_id in matches])

            # One query for each combination of IDs, as names can stand for
            # several. An unknown name leaves no combinations.
            for conditions in product(*options):
                assets.update((a["id"], a) for a in self.get_assets(conditions, with_exif))
        return list(assets.values())

    def get_asset_exif(self, asset_id: str) -> dict:
        """Get what Immich knows about a photo, such as its description and location."""
        try:
            r = self.session.get(
                f"{self.base_url}/api/assets/{asset_id}",
                headers=self.headers,
                timeout=10
            )
            r.raise_for_status()
            return (r.json() or {}).get("exifInfo") or {}
        except Exception as e:
            logger.warning(f"Failed to get details of asset {asset_id}: {e}")
        return {}

    def fetch_raw_bytes(self, asset_url: str) -> bytes | None:
        try:
            r = self.session.get(asset_url, headers=self.headers, timeout=40)
            r.raise_for_status()
            return r.content
        except Exception as e:
            logger.error(f"Failed to fetch raw bytes from {asset_url}: {e}")
            return None

    def get_image(self, filters: list[list[tuple[str, str]]], dimensions: tuple[int, int], resize: bool = True, show_captions: bool = False, orientation: str | None = None, randomize: bool = True, use_previews: bool = False, with_location: bool = False) -> tuple[Image.Image, list[str], date | None] | None:
        """Return a photo, its location if requested (see format_location), and the day it was taken."""
        try:
            assets = self.find_assets(filters, with_exif=bool(orientation))
        except Exception as e:
            logger.error(f"Error retrieving assets from {self.base_url}: {e}")
            return None

        if not assets:
            logger.error(f"No photos match {describe_filters(filters)}.")
            return None

        if orientation:
            assets = [a for a in assets if matches_orientation(a, orientation)]
            if not assets:
                logger.error(f"None of the matching assets are in {orientation} format.")
                return None

        if randomize:
            selected_asset = choice(assets)
        else:
            groups = sorted(sorted([kind, name.casefold()] for kind, name in group) for group in filters)
            cursor_key = json.dumps([groups, orientation])
            selected_asset = next_in_order(assets, cursor_key)
        asset_id = selected_asset["id"]
        original_url = f"{self.base_url}/api/assets/{asset_id}/original"
        # "edited" applies edits made in Immich (2.5+); older servers ignore it
        if use_previews:
            asset_url = f"{self.base_url}/api/assets/{asset_id}/thumbnail?size=preview&edited=true"
        else:
            asset_url = f"{original_url}?edited=true"

        exif = self.get_asset_exif(asset_id) if show_captions or with_location else {}
        location = format_location(exif) if with_location else []
        if with_location and not location:
            logger.info(f"No location found for asset {asset_id}")

        caption = None
        if show_captions:
            # Step 1: Check Immich database description (cheap, takes priority)
            match = CAPTION_PATTERN.search(exif.get("description") or "")
            caption = match.group(1).strip() if match else None

            # Step 2: Fall back to IPTC metadata, which needs the full original
            # file. Skipped with previews, whose point is to avoid that download.
            if not caption and not use_previews:
                raw_bytes = self.fetch_raw_bytes(original_url)
                if raw_bytes:
                    caption = extract_iptc_caption_from_bytes(raw_bytes)

            # Truncate to 35 characters
            if caption and len(caption) > 35:
                caption = caption[:35] + "..."

            if not caption:
                logger.info(f"No caption found for asset {asset_id}")

        img = self.image_loader.from_url(
            asset_url,
            dimensions,
            timeout_ms=40000,
            resize=resize,
            headers=self.headers
        )

        if not img:
            logger.error(f"Failed to load image {asset_id} from Immich")
            return None

        if caption:
            img = img.convert("RGBA")
            img = draw_caption(img, caption)
            img = img.convert("RGB")

        return img, location, get_date_taken(selected_asset)

class Immich(BasePlugin):
    def generate_settings_template(self):
        template_params = super().generate_settings_template()
        template_params["api_key"] = {
            "required": True,
            "service": "Immich",
            "expected_key": "IMMICH_KEY",
        }
        # Pass LUT options and data to the template
        lut_list = load_lut_list()
        template_params["lut_options"] = [
            {"value": entry.get("lut_name", ""), "label": entry.get("display name", entry.get("lut_name", ""))}
            for entry in lut_list
            if entry.get("lut_name")
        ]
        template_params["lut_data"] = {
            entry["lut_name"]: entry
            for entry in lut_list
            if entry.get("lut_name")
        }

        return template_params

    def generate_image(self, settings, device_config):
        orientation = device_config.get_config("orientation")
        dimensions = device_config.get_resolution()
        if orientation == "vertical":
            dimensions = dimensions[::-1]

        album_provider = settings.get("albumProvider") or "Immich"

        use_padding = settings.get("padImage") == "true"
        background_option = settings.get("backgroundOption", "blur")
        show_captions = settings.get("showCaptions") == "true"
        use_previews = settings.get("usePreviews") == "true"
        location_corner = settings.get("locationCorner")
        date_corner = settings.get("dateCorner")
        # Settings saved before this toggle had any effect don't contain "false"
        randomize = settings.get("randomize") != "false"

        match album_provider:
            case "Immich":
                key = device_config.load_env_key("IMMICH_KEY")
                if not key:
                    raise RuntimeError("Immich API Key not configured.")

                url = normalize_base_url(settings.get("url"))
                if not url:
                    raise RuntimeError("Immich URL is required.")

                filters = parse_filters(settings)
                if not filters:
                    raise RuntimeError("Select at least one album, tag or person.")

                # Not "orientation", which is the display's own setting
                photo_orientation = settings.get("photoOrientation")
                if photo_orientation == "display":
                    photo_orientation = "landscape" if dimensions[0] >= dimensions[1] else "portrait"
                elif photo_orientation not in ("landscape", "portrait"):
                    photo_orientation = None

                provider = ImmichProvider(url, key, self.image_loader)
                result = provider.get_image(
                    filters,
                    dimensions,
                    resize=not use_padding,
                    show_captions=show_captions,
                    orientation=photo_orientation,
                    randomize=randomize,
                    use_previews=use_previews,
                    with_location=location_corner in CORNERS
                )
                if not result:
                    raise RuntimeError("Failed to load image, please check logs.")
                img, location, date_taken = result
            case _:
                raise RuntimeError(f"Unsupported album provider: {album_provider}")

        lut = None
        lut_name = (settings.get("lut") or "").strip()
        if lut_name:
            lut = find_lut_by_name(lut_name)
            if lut:
                logger.info(f"Applying LUT '{lut_name}'")
            else:
                logger.warning(f"LUT '{lut_name}' not found in lut.json")
        lut = lut or {}

        # Before padding, as the background would distort the measured exposure
        if lut.get("auto_tone"):
            if use_padding:
                img = ImageOps.contain(img, dimensions, method=Image.Resampling.LANCZOS)
            img = apply_auto_tone(img, float(lut["auto_tone"]))

        if use_padding:
            if background_option == "blur":
                img = pad_image_blur(img, dimensions)
            else:
                background_color = ImageColor.getcolor(settings.get("backgroundColor") or "white", img.mode)
                img = ImageOps.pad(img, dimensions, color=background_color, method=Image.Resampling.LANCZOS)

        if lut.get("channel_adjust"):
            img = apply_channel_adjust(img, lut["channel_adjust"])

        # Merge slider values: defaults -> LUT sliders -> page/UI settings
        enhancement_settings = {}
        for k in ENHANCEMENTS:
            values = (settings.get(k), (lut.get("sliders") or {}).get(k), 1.0)
            enhancement_settings[k] = float(next(v for v in values if v not in (None, "")))
        img = apply_image_enhancement(img, enhancement_settings)

        # InkyPi applies its own image settings to every plugin's image after this
        system_settings = device_config.get_config("image_settings") or {}
        active = {k: system_settings[k] for k in ENHANCEMENTS if float(system_settings.get(k, 1.0)) != 1.0}
        if active:
            logger.warning(f"InkyPi's own image settings {active} are applied on top. Set them to 1.0 for best results.")

        # At the final size and after the adjustments, to keep small text sharp
        corner_lines: dict[str, list[list[str]]] = {}
        if location:
            corner_lines.setdefault(location_corner, []).append(location)
        if date_taken and date_corner in CORNERS:
            date_format = DATE_FORMATS.get(settings.get("dateFormat"), DATE_FORMATS["dmy"])
            corner_lines.setdefault(date_corner, []).append([date_taken.strftime(date_format)])
        scale = TEXT_SIZES.get(settings.get("textSize"), TEXT_SIZES["small"])
        for corner, lines in corner_lines.items():
            img = draw_corner_text(img, lines, corner, scale)

        # Must be last, as any later change would make the driver dither again
        if lut.get("palette") and lut.get("quantize"):
            img = apply_palette_quantize(img, lut, get_driver_inks(device_config))

        return img
