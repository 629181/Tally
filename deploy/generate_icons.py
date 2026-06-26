from __future__ import annotations

from collections import deque
from pathlib import Path

from PIL import Image


ICON_SPECS = [
    {
        "source": "OS FollowUp.png",
        "png_output": "OS FollowUp Transparent.png",
        "ico_output": "OS FollowUp.ico",
    },
    {
        "source": "OS FollowUp Admin.png",
        "png_output": "OS FollowUp Admin Transparent.png",
        "ico_output": "OS FollowUp Admin.ico",
    },
]


def _is_colorful(pixel: tuple[int, int, int, int]) -> bool:
    red, green, blue, alpha = pixel
    if alpha < 16:
        return False
    spread = max(red, green, blue) - min(red, green, blue)
    return spread >= 18 and max(red, green, blue) >= 40


def _is_background_candidate(pixel: tuple[int, int, int, int]) -> bool:
    red, green, blue, alpha = pixel
    if alpha < 16:
        return True
    value = max(red, green, blue)
    spread = value - min(red, green, blue)
    return value >= 205 and spread <= 50


def _find_color_bbox(image: Image.Image) -> tuple[int, int, int, int] | None:
    width, height = image.size
    pixels = image.load()
    left = width
    top = height
    right = -1
    bottom = -1

    for y_pos in range(height):
        for x_pos in range(width):
            if _is_colorful(pixels[x_pos, y_pos]):
                left = min(left, x_pos)
                top = min(top, y_pos)
                right = max(right, x_pos)
                bottom = max(bottom, y_pos)

    if right < left or bottom < top:
        return None
    return left, top, right + 1, bottom + 1


def _square_crop_box(
    bbox: tuple[int, int, int, int],
    width: int,
    height: int,
    expand_ratio: float,
) -> tuple[int, int, int, int]:
    left, top, right, bottom = bbox
    box_width = right - left
    box_height = bottom - top
    side = int(max(box_width, box_height) * expand_ratio)
    center_x = (left + right) / 2
    center_y = (top + bottom) / 2

    crop_left = int(round(center_x - side / 2))
    crop_top = int(round(center_y - side / 2))
    crop_right = crop_left + side
    crop_bottom = crop_top + side

    if crop_left < 0:
        crop_right -= crop_left
        crop_left = 0
    if crop_top < 0:
        crop_bottom -= crop_top
        crop_top = 0
    if crop_right > width:
        shift = crop_right - width
        crop_left = max(0, crop_left - shift)
        crop_right = width
    if crop_bottom > height:
        shift = crop_bottom - height
        crop_top = max(0, crop_top - shift)
        crop_bottom = height

    side = min(crop_right - crop_left, crop_bottom - crop_top)
    crop_right = crop_left + side
    crop_bottom = crop_top + side
    return crop_left, crop_top, crop_right, crop_bottom


def _clear_border_background(image: Image.Image) -> Image.Image:
    width, height = image.size
    pixels = image.load()
    visited: set[tuple[int, int]] = set()
    queue: deque[tuple[int, int]] = deque()

    for x_pos in range(width):
        queue.append((x_pos, 0))
        queue.append((x_pos, height - 1))
    for y_pos in range(height):
        queue.append((0, y_pos))
        queue.append((width - 1, y_pos))

    while queue:
        x_pos, y_pos = queue.popleft()
        if (x_pos, y_pos) in visited:
            continue
        if x_pos < 0 or x_pos >= width or y_pos < 0 or y_pos >= height:
            continue
        visited.add((x_pos, y_pos))

        pixel = pixels[x_pos, y_pos]
        if not _is_background_candidate(pixel):
            continue

        pixels[x_pos, y_pos] = (pixel[0], pixel[1], pixel[2], 0)
        queue.extend(
            [
                (x_pos - 1, y_pos),
                (x_pos + 1, y_pos),
                (x_pos, y_pos - 1),
                (x_pos, y_pos + 1),
            ]
        )

    return image


def _filter_low_color_components(image: Image.Image) -> Image.Image:
    width, height = image.size
    pixels = image.load()
    visited: set[tuple[int, int]] = set()
    components: list[dict[str, object]] = []

    for y_pos in range(height):
        for x_pos in range(width):
            if (x_pos, y_pos) in visited:
                continue
            if pixels[x_pos, y_pos][3] == 0:
                continue

            queue: deque[tuple[int, int]] = deque([(x_pos, y_pos)])
            component: list[tuple[int, int]] = []
            colorful_pixels = 0
            left = width
            top = height
            right = -1
            bottom = -1

            while queue:
                current_x, current_y = queue.popleft()
                if (current_x, current_y) in visited:
                    continue
                if current_x < 0 or current_x >= width or current_y < 0 or current_y >= height:
                    continue
                if pixels[current_x, current_y][3] == 0:
                    continue

                visited.add((current_x, current_y))
                component.append((current_x, current_y))
                left = min(left, current_x)
                top = min(top, current_y)
                right = max(right, current_x)
                bottom = max(bottom, current_y)
                if _is_colorful(pixels[current_x, current_y]):
                    colorful_pixels += 1

                queue.extend(
                    [
                        (current_x - 1, current_y),
                        (current_x + 1, current_y),
                        (current_x, current_y - 1),
                        (current_x, current_y + 1),
                    ]
                )

            components.append(
                {
                    "pixels": component,
                    "colorful_pixels": colorful_pixels,
                    "bbox": (left, top, right + 1, bottom + 1),
                }
            )

    primary = max(components, key=lambda item: int(item["colorful_pixels"])) if components else None
    primary_bbox = primary["bbox"] if primary else (0, 0, width, height)
    primary_left, primary_top, primary_right, primary_bottom = primary_bbox
    padding = int(max(primary_right - primary_left, primary_bottom - primary_top) * 0.22)
    keep_left = max(0, primary_left - padding)
    keep_top = max(0, primary_top - padding)
    keep_right = min(width, primary_right + padding)
    keep_bottom = min(height, primary_bottom + padding)

    for component_info in components:
        colorful_pixels = int(component_info["colorful_pixels"])
        left, top, right, bottom = component_info["bbox"]
        intersects_keep_zone = not (
            right < keep_left
            or left > keep_right
            or bottom < keep_top
            or top > keep_bottom
        )

        if colorful_pixels >= 12 and intersects_keep_zone:
            continue

        for current_x, current_y in component_info["pixels"]:
            red, green, blue, _ = pixels[current_x, current_y]
            pixels[current_x, current_y] = (red, green, blue, 0)

    return image


def _build_icon_canvas(image: Image.Image) -> Image.Image:
    alpha_bbox = image.getbbox()
    if not alpha_bbox:
        return image

    cropped = image.crop(alpha_bbox)
    canvas_size = 512
    padding = 16
    available = canvas_size - padding * 2
    resized = cropped.copy()
    resized.thumbnail((available, available), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    offset_x = (canvas_size - resized.width) // 2
    offset_y = (canvas_size - resized.height) // 2
    canvas.paste(resized, (offset_x, offset_y), resized)
    return canvas


def generate_icon(source_path: Path, png_output_path: Path, ico_output_path: Path) -> None:
    image = Image.open(source_path).convert("RGBA")
    bbox = _find_color_bbox(image)
    cropped = image.crop(_square_crop_box(bbox, *image.size, 1.12)) if bbox else image
    transparent = _clear_border_background(cropped)
    transparent = _filter_low_color_components(transparent)

    refined_bbox = _find_color_bbox(transparent)
    if refined_bbox:
        transparent = transparent.crop(_square_crop_box(refined_bbox, *transparent.size, 1.06))

    icon_canvas = _build_icon_canvas(transparent)

    icon_canvas.save(png_output_path)
    icon_canvas.save(ico_output_path, sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])


def main() -> int:
    root_dir = Path(__file__).resolve().parent.parent
    icons_dir = root_dir / "Icons"

    for spec in ICON_SPECS:
        generate_icon(
            icons_dir / spec["source"],
            icons_dir / spec["png_output"],
            icons_dir / spec["ico_output"],
        )
        print(f"Generated {spec['ico_output']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())