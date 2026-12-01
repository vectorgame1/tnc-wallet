from io import BytesIO
from pathlib import Path
from hashlib import sha256

from PIL import Image, ImageDraw, ImageFont, ImageFilter

WIDTH, HEIGHT = 1080, 720
BG = (7, 10, 16)
PANEL = (16, 23, 31)
INK = (245, 247, 250)
MUTED = (157, 170, 181)
LIME = (227, 199, 140)
GOOD = (127, 209, 177)
BAD = (236, 129, 133)


def get_font(size, bold=False):
    names = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for name in names:
        if Path(name).exists():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default()


def money(value):
    return f"{float(value):,.2f}".replace(",", " ").rstrip("0").rstrip(".")


def base_image(variant="account"):
    """Premium winter artwork: quiet aurora, alpine horizon and champagne detailing."""
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    pixels = image.load()
    # Deep navy vertical gradient; deterministic and inexpensive to render.
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        row = (
            int(7 + 5 * t),
            int(11 + 8 * t),
            int(18 + 12 * t),
        )
        for x in range(WIDTH):
            pixels[x, y] = row

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((500, -430, 1370, 430), fill=(119, 164, 194, 46))
    gd.ellipse((690, -280, 1190, 260), fill=(225, 199, 140, 28))
    gd.ellipse((-360, 380, 500, 1120), fill=(80, 125, 157, 25))
    glow = glow.filter(ImageFilter.GaussianBlur(115))
    image = Image.alpha_composite(image.convert("RGBA"), glow)
    draw = ImageDraw.Draw(image, "RGBA")

    # Fine editorial frame and a quiet alpine silhouette, not a generic crypto emblem.
    draw.rounded_rectangle(
        (34, 34, 1046, 686), radius=30,
        fill=(10, 17, 25, 188), outline=(220, 232, 240, 34), width=2
    )
    draw.line((76, 170, 1004, 170), fill=(220, 232, 240, 34), width=2)
    draw.rounded_rectangle((76, 72, 82, 132), radius=3, fill=(*LIME, 255))
    draw.text((104, 76), "TOKENS  /  WINTER EDITION", font=get_font(21, True), fill=INK)
    draw.text((104, 113), "A QUIETER WAY TO MANAGE YOUR ACCOUNT", font=get_font(12, True), fill=(169, 200, 220, 230))

    # Abstract distant mountain ridge and frozen lake, kept behind all copy.
    ridge = [(650, 492), (748, 374), (810, 430), (886, 322), (1004, 466), (1004, 610), (650, 610)]
    draw.polygon(ridge, fill=(32, 54, 68, 150))
    draw.line(ridge[:5], fill=(180, 207, 220, 88), width=3)
    draw.polygon([(650, 530), (820, 485), (1004, 530), (1004, 630), (650, 630)], fill=(104, 145, 164, 24))
    draw.line((670, 568, 1000, 568), fill=(210, 226, 235, 24), width=2)

    # Small snow points and restrained four-point stars.
    seed = sha256(str(variant).encode("utf-8")).digest()
    for index in range(34):
        x = 650 + ((seed[index % len(seed)] * 13 + index * 47) % 350)
        y = 205 + ((seed[(index + 7) % len(seed)] * 5 + index * 29) % 360)
        radius = 1 if index % 4 else 2
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=(220, 235, 244, 105))
    for x, y, size in ((920, 230, 10), (990, 390, 6), (735, 285, 5)):
        draw.line((x-size, y, x+size, y), fill=(227, 199, 140, 115), width=2)
        draw.line((x, y-size, x, y+size), fill=(227, 199, 140, 115), width=2)

    draw.text((78, 632), "TOKENS  /  YOUR ACCOUNT. YOUR SEASON.", font=get_font(12, True), fill=MUTED)
    draw.text((1000, 632), "2026", font=get_font(12, True), fill=(169, 200, 220, 190), anchor="ra")
    return image


def finish(image):
    output = BytesIO()
    image.convert("RGB").save(output, format="PNG", optimize=True)
    output.seek(0)
    return output


def create_section_image(section, title, subtitle, detail=""):
    image = base_image(section)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.text((94, 218), str(section).upper()[:48], font=get_font(18, True), fill=LIME)
    draw.text((90, 285), str(title)[:28], font=get_font(51, True), fill=INK)
    draw.text((94, 366), str(subtitle)[:54], font=get_font(24), fill=MUTED)
    if detail:
        draw.rounded_rectangle((92, 445, 690, 525), radius=13, fill=(227, 199, 140, 22), outline=(227, 199, 140, 110), width=2)
        draw.text((118, 485), str(detail)[:48], font=get_font(18, True), fill=LIME, anchor="lm")
    return finish(image)


def create_transaction_image(amount, operation="deposit", username="TNC USER", operation_id=""):
    styles = {
        "deposit": ("ACCOUNT CREDIT", "+", GOOD, "TKS credited to your TOKENS account"),
        "withdraw": ("ACCOUNT DEBIT", "−", BAD, "TKS deducted from your TOKENS account"),
        "received": ("TRANSFER RECEIVED", "+", GOOD, "Incoming internal transfer"),
        "sent": ("TRANSFER SENT", "−", BAD, "Outgoing internal transfer"),
        "bonus": ("ACCOUNT BONUS", "+", LIME, "A bonus was credited"),
        "reward": ("REWARD", "+", LIME, "An achievement reward was credited"),
        "refund": ("REFUND", "+", GOOD, "Funds returned to your account"),
    }
    title, sign, color, subtitle = styles.get(operation, styles["deposit"])
    image = base_image(operation)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.text((94, 214), title, font=get_font(19, True), fill=color)
    draw.text((88, 285), f"{sign}{money(amount)}", font=get_font(78, True), fill=INK)
    draw.text((96, 382), "TKS  /  TOKENS", font=get_font(22, True), fill=LIME)
    draw.text((96, 432), subtitle, font=get_font(19), fill=MUTED)
    draw.line((94, 510, 690, 510), fill=(255, 255, 255, 28), width=2)
    draw.text((96, 542), str(username)[:32], font=get_font(17, True), fill=INK)
    if operation_id:
        draw.text((96, 576), f"REFERENCE  /  {str(operation_id)[:26]}", font=get_font(12), fill=MUTED)
    return finish(image)
