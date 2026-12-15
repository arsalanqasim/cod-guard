"""Render the same QR across the portal, CLI, and tunneled presenter card."""

from base64 import b64encode
from html import escape
from io import BytesIO
from urllib.parse import urlencode

import qrcode
from qrcode.image.pure import PyPNGImage


def qr_image(url):
    with BytesIO() as png:
        qrcode.make(url, image_factory=PyPNGImage).save(png)
        return "data:image/png;base64," + b64encode(png.getvalue()).decode("ascii")


def render_card(order, link):
    whatsapp = "https://wa.me/?" + urlencode({"text": f"COD-Guard classroom test order {order}. {link}"})
    connection = ("Join the same Wi-Fi as this laptop, then scan the code." if link.startswith("http://")
                  else "Scan the code with your phone to open the buyer page.")
    return f'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Verify test order | COD-Guard</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#edf4f2;color:#162f2d;font:1rem/1.5 'Segoe UI',system-ui,sans-serif}}
main{{width:min(92%,66rem);margin:clamp(1rem,8vh,6rem) auto;border:1px solid #b6ccc5;border-radius:1.25rem;
overflow:hidden;background:#fcfffd}}header{{padding:1rem 2rem;background:#143e38;color:#fff;font-weight:750}}
article{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:2rem;
padding:clamp(1.25rem,5vw,4rem);align-items:center}}h1{{font:700 clamp(2.4rem,5vw,4rem)/1 Georgia,serif;margin:.6rem 0 1rem}}
strong{{color:#0c594d}}p{{color:#3d5c56;max-width:32ch}}img{{width:min(100%,23rem);justify-self:center;border:1px solid #b6ccc5}}
a{{color:#0c594d;display:inline-block;margin:0 1rem .6rem 0;text-underline-offset:.18em;font-weight:650}}
a:focus-visible{{outline:3px solid #935416;outline-offset:3px}}
</style><main><header>COD-Guard</header><article><section>
<strong>Classroom test order #{escape(order)}</strong><h1>Verify on your phone</h1>
<p>{connection} The link expires five minutes after it is created.</p>
<a href="{escape(link)}" rel="noreferrer">Open buyer page</a>
<a href="{escape(whatsapp)}" target="_blank" rel="noreferrer">Share manually in WhatsApp</a>
</section><img alt="QR code for the buyer verification page" src="{qr_image(link)}">
</article></main></html>'''
