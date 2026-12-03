"""Draws the Artist Collector icon (PNG + multi-size ICO) with Pillow."""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PNG_TARGET = ROOT / "assets" / "icon.png"
ICO_TARGET = ROOT / "assets" / "icon.ico"
SIZES = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]

CANVAS = 1024
NAVY = (26, 29, 50, 255)
NAVY_LIGHT = (38, 43, 74, 255)
FOLDER_BACK = (57, 66, 116, 255)
FOLDER_FRONT = (76, 87, 150, 255)
ACCENT = (128, 110, 255, 255)
WHITE = (246, 247, 252, 255)


def draw_icon() -> Image.Image:
    image = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # Rounded-square app tile.
    draw.rounded_rectangle((30, 30, 994, 994), radius=210, fill=NAVY)

    # Soft accent halo behind the notes.
    draw.ellipse((210, 150, 814, 754), fill=NAVY_LIGHT)

    # Open folder / crate.
    draw.rounded_rectangle((232, 548, 470, 648), radius=30, fill=FOLDER_BACK)
    draw.rounded_rectangle((232, 606, 792, 828), radius=34, fill=FOLDER_BACK)
    draw.rounded_rectangle((232, 652, 792, 844), radius=34, fill=FOLDER_FRONT)
    draw.rounded_rectangle((232, 786, 792, 844), radius=24, fill=ACCENT)

    # Beamed eighth notes.
    draw.ellipse((366, 512, 518, 624), fill=WHITE)
    draw.ellipse((602, 468, 754, 580), fill=WHITE)
    draw.rounded_rectangle((486, 240, 524, 560), radius=18, fill=WHITE)
    draw.rounded_rectangle((722, 196, 760, 516), radius=18, fill=WHITE)
    draw.polygon(
        [(486, 262), (760, 218), (760, 306), (486, 350)],
        fill=WHITE,
    )

    return image


def main() -> None:
    icon = draw_icon()
    PNG_TARGET.parent.mkdir(parents=True, exist_ok=True)
    icon.save(PNG_TARGET)
    icon.resize((256, 256), Image.LANCZOS).save(
        ICO_TARGET, format="ICO", sizes=SIZES
    )
    print(f"Wrote {PNG_TARGET} and {ICO_TARGET}")


if __name__ == "__main__":
    main()
