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



def create_autoria_section_image(section, title, subtitle, detail=""):
    """Create local AUTORIA artwork for Telegram section cards."""
    width, height = 1080, 720
    image = Image.new("RGB", (width, height), (8, 13, 24))
    pixels = image.load()
    for y in range(height):
        t = y / max(1, height - 1)
        row = (int(9 + 10*t), int(18 + 16*t), int(35 + 28*t))
        for x in range(width):
            pixels[x, y] = row
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((600, -300, 1320, 420), fill=(39, 147, 226, 65))
    gd.ellipse((-280, 350, 500, 1000), fill=(137, 82, 220, 45))
    glow = glow.filter(ImageFilter.GaussianBlur(100))
    image = Image.alpha_composite(image.convert("RGBA"), glow)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.rounded_rectangle((30, 30, 1050, 690), radius=34,
                           fill=(7, 13, 24, 190), outline=(120, 190, 240, 75), width=2)
    draw.rounded_rectangle((74, 70, 82, 136), radius=4, fill=(91, 205, 255, 255))
    draw.text((105, 73), "AUTORIA", font=get_font(34, True), fill=(244, 249, 255, 255))
    draw.text((108, 119), "THE AUTOMOTIVE COLLECTION",
              font=get_font(15, True), fill=(151, 201, 239, 255))
    draw.line((76, 170, 1004, 170), fill=(130, 185, 225, 65), width=2)
    draw.text((86, 220), str(section).upper()[:32],
              font=get_font(17, True), fill=(111, 205, 255, 255))
    draw.text((82, 280), str(title)[:26],
              font=get_font(47, True), fill=(247, 250, 255, 255))
    draw.text((88, 360), str(subtitle)[:52],
              font=get_font(22), fill=(183, 205, 228, 255))
    if detail:
        draw.rounded_rectangle((86, 430, 760, 500), radius=16,
                               fill=(54, 115, 170, 55), outline=(105, 190, 245, 115), width=2)
        draw.text((112, 465), str(detail)[:58],
                  font=get_font(17, True), fill=(166, 221, 255, 255), anchor="lm")
    # A generic illustrated sports-car silhouette, not a photo of a specific model.
    draw.ellipse((690, 540, 1010, 645), fill=(0, 0, 0, 75))
    draw.rounded_rectangle((720, 515, 970, 585), radius=28,
                           fill=(25, 67, 103, 230), outline=(113, 204, 255, 230), width=3)
    draw.polygon([(760, 520), (812, 472), (900, 472), (950, 520)],
                 fill=(36, 91, 137, 235), outline=(113, 204, 255, 230))
    draw.line((812, 480, 890, 480), fill=(160, 222, 255, 180), width=3)
    for cx in (780, 920):
        draw.ellipse((cx-26, 560, cx+26, 612), fill=(5, 10, 18, 255),
                     outline=(150, 205, 240, 255), width=5)
        draw.ellipse((cx-10, 576, cx+10, 596), fill=(102, 169, 215, 255))
    draw.text((86, 635), "COLLECT · DISCOVER · EXCHANGE",
              font=get_font(13, True), fill=(151, 180, 209, 230))
    return finish(image)
