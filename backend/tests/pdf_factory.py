"""Builds multi-page textbook-like PDFs with PyMuPDF: header/footer, headings, two columns, images, vector figures, captions."""
import io

import pymupdf
from PIL import Image

LOREM = ("Energy is the capacity to do work and it is measured in joules. Power is the rate at which energy is transferred, "
         "measured in watts. A solar panel converts sunlight into electricity and the output depends on the light available.")


def png(color=(40, 120, 200), size=(240, 160)):
    image = Image.new("RGB", size, color)
    for x in range(0, size[0], 8):  # stripes so the image is not trivially compressible
        for y in range(size[1]):
            image.putpixel((x, y), (255 - color[0], color[1], color[2]))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def para(page, y, text, size=11, x0=72, x1=523, font="helv", height=60):
    page.insert_textbox(pymupdf.Rect(x0, y, x1, y + height), text, fontsize=size, fontname=font)


def frame(page, number, logo):
    page.insert_text((72, 30), "Physics 101 - Course Notes", fontsize=9)
    page.insert_text((280, 825), f"Page {number}", fontsize=9)
    page.insert_image(pymupdf.Rect(500, 12, 520, 32), stream=logo)  # repeated logo in the header


def vector_figure(page, x, y):
    page.draw_rect(pymupdf.Rect(x, y, x + 200, y + 120), color=(0, 0, 0))
    for i in range(1, 8):
        page.draw_line((x, y + 15 * i), (x + 200, y + 15 * i), color=(0.6, 0.6, 0.6))
    page.draw_polyline([(x, y + 110), (x + 60, y + 40), (x + 120, y + 70), (x + 200, y + 10)], color=(1, 0, 0), width=2)


def build_textbook(pages=3, outline=False):
    logo, photo = png((200, 30, 30), (30, 30)), png()
    pdf = pymupdf.open()
    for number in range(1, pages + 1):
        page = pdf.new_page()
        frame(page, number, logo)
        if number == 1:
            para(page, 70, "Chapter 1 Energy", size=22, font="hebo", height=40)
            para(page, 115, "1.1 Power and energy", size=15, font="hebo", height=30)
            para(page, 150, LOREM + " As shown in Figure 1.1, sunlight becomes current. Table 1 lists the units.", height=70)
            page.insert_image(pymupdf.Rect(150, 230, 390, 390), stream=photo)
            para(page, 395, "Figure 1.1: Energy flow through a solar panel.", size=9, height=20)
            para(page, 440, "Table 1. Units of energy and power", size=9, height=16)
            for i in range(5):
                page.draw_line((72, 460 + 14 * i), (400, 460 + 14 * i))
            for i in range(4):
                page.draw_line((72 + 110 * i, 460), (72 + 110 * i, 516))
            para(page, 540, "Energy equals power multiplied by time, E = P x t.", height=20)
        elif number == 2:
            para(page, 70, "1.2 Voltage and current", size=15, font="hebo", height=30)
            para(page, 110, "LEFTONE " + LOREM, x0=60, x1=290, height=110)
            para(page, 230, "LEFTTWO " + LOREM, x0=60, x1=290, height=110)
            para(page, 110, "RIGHTONE " + LOREM + " Figures 1.1 and 1.2 compare the two cases.", x0=310, x1=540, height=110)
            para(page, 230, "RIGHTTWO " + LOREM, x0=310, x1=540, height=110)
            vector_figure(page, 200, 360)
            para(page, 485, "Fig. 1.2 Voltage versus time for the panel.", size=9, height=20)
        else:
            para(page, 70, f"1.{number} More on topic {number}", size=15, font="hebo", height=30)
            para(page, 110, LOREM + " The trend in Fig. 1.2 continues here. Compare Figure 9.9 elsewhere.", height=80)
            para(page, 200, LOREM, height=60)
    if outline:
        pdf.set_toc([[1, "Chapter 1 Energy", 1], [2, "1.1 Power and energy", 1], [2, "1.2 Voltage and current", 2]]
                    + [[2, f"1.{n} More on topic {n}", n] for n in range(3, pages + 1)])
    data = pdf.tobytes()
    pdf.close()
    return data
