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
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((590, -300, 1340, 440), fill=(227, 199, 140, 36))
    gd.ellipse((-320, 420, 440, 1100), fill=(126, 177, 207, 38))
    gd.ellipse((360, 260, 940, 840), fill=(166, 198, 218, 19))
    glow = glow.filter(ImageFilter.GaussianBlur(100))
    image = Image.alpha_composite(image.convert("RGBA"), glow)
    draw = ImageDraw.Draw(image, "RGBA")

    # Editorial frame: no coin, neon outline, or generic crypto badge.
    draw.rounded_rectangle((38, 38, 1042, 682), radius=34, fill=(*PANEL, 250), outline=(255, 255, 255, 25), width=2)
    draw.rounded_rectangle((38, 38, 52, 682), radius=7, fill=(*LIME, 255))
    draw.text((92, 80), "TOKENS  /  WINTER ACCOUNT", font=get_font(22, True), fill=INK)
    draw.text((92, 119), "WALLET  •  TRANSFERS  •  WINTER 2026", font=get_font(14, True), fill=LIME)
    draw.line((92, 164, 986, 164), fill=(255, 255, 255, 36), width=2)
    for x in range(100, 980, 44):
        draw.line((x, 177, x, 188), fill=(255, 255, 255, 13), width=1)

    # Restrained winter details: fine snow points and champagne starbursts.
    for x, y, radius in ((892, 104, 3), (938, 132, 2), (978, 92, 2), (842, 146, 2)):
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=(220, 235, 245, 170))
    for x, y, size in ((934, 214, 13), (1000, 354, 8), (728, 584, 7)):
        draw.line((x-size, y, x+size, y), fill=(227, 199, 140, 130), width=2)
        draw.line((x, y-size, x, y+size), fill=(227, 199, 140, 130), width=2)
        draw.line((x-size//2, y-size//2, x+size//2, y+size//2), fill=(220, 235, 245, 95), width=1)
        draw.line((x-size//2, y+size//2, x+size//2, y-size//2), fill=(220, 235, 245, 95), width=1)

    # Layered abstract glass monoliths give every account screen its own visual identity.
    seed = sha256(str(variant).encode("utf-8")).digest()
    slab = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    sd = ImageDraw.Draw(slab)
    shift = seed[0] % 34
    points = [(710+shift, 238), (934, 282+shift), (1005, 536), (786-shift, 604), (680, 448)]
    sd.polygon([(x+15,y+20) for x,y in points], fill=(0,0,0,100))
    sd.polygon(points, fill=(198,151,77,45), outline=(246,211,143,150))
    sd.line([points[0],points[1],points[2]], fill=(255,237,193,205), width=5)
    sd.line([points[2],points[3],points[4]], fill=(111,151,218,135), width=4)
    sd.polygon([(752,274),(913,314),(964,493),(802,548)], fill=(236,198,121,28))
    sd.line([(752,274),(802,548)], fill=(255,255,255,70), width=2)
    slab = slab.filter(ImageFilter.GaussianBlur(1.2))
    image = Image.alpha_composite(image, slab)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.text((92, 625), "TOKENS  /  YOUR ACCOUNT. YOUR SEASON.", font=get_font(14, True), fill=MUTED)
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
        draw.rounded_rectangle((92, 445, 690, 525), radius=13, fill=(238, 193, 96, 22), outline=(238, 193, 96, 110), width=2)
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
