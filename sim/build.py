"""Builds sim/index.html: cuts the character sprites out of docs/img/characters.png and inlines them in template.html."""
import base64, io, os
from PIL import Image, ImageChops, ImageFilter
here = os.path.dirname(os.path.abspath(__file__))
sheet = Image.open(os.path.join(here, '..', 'docs', 'img', 'characters.png')).convert('RGB')
CY = [113, 268, 425, 580, 742, 895]; CX = [247 + i * 156.2 for i in range(6)]; CW, CH = 170, 160
out = Image.new('RGBA', (CW * 6, CH * 6), (0, 0, 0, 0))
for r in range(6):
    for c in range(6):
        cr = sheet.crop((int(CX[c] - CW / 2), int(CY[r] - CH / 2), int(CX[c] + CW / 2), int(CY[r] + CH / 2)))
        bg = cr.getpixel((2, 2))
        m = ImageChops.difference(cr, Image.new('RGB', cr.size, bg)).convert('L').point(lambda v: 255 if v > 12 else 0)
        m = m.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(1))
        cr = cr.convert('RGBA'); cr.putalpha(m); out.paste(cr, (c * CW, r * CH))
buf = io.BytesIO(); out.save(buf, 'PNG', optimize=True)
html = open(os.path.join(here, 'template.html'), encoding='utf-8').read()
open(os.path.join(here, 'index.html'), 'w', encoding='utf-8').write(html.replace('__SPRITE__', 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()))
print('sim/index.html written')
