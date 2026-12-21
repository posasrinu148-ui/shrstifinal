"""Generate small demo PDFs for manual testing (Telugu, Bengali, Hindi, Assamese).

Requires PyMuPDF (fitz) and an Indic-capable TTF font (e.g., Noto Sans Telugu /
Noto Sans Bengali / Noto Sans Devanagari or Windows Nirmala UI).
Creates PDFs under ./data/demo_pdfs/ (outside datasets/ and language_rules/).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import BASE_DIR, load_settings
from app.services.exporter import find_indic_font

SAMPLES = [
    (
        "demo_assamese_notice.pdf",
        "as",
        0,
        "অসম চৰকাৰৰ  বিজ্ঞপ্তি ।\n"
        "এই জাননীত উল্লেখ থকা তথ্যসমূহ  পৰ্যালোচনাৰ বাবে প্ৰেৰণ কৰা হৈছে।\n"
        "সকলো বিভাগক সময়মতে প্ৰতিবেদন  দাখিল কৰিবলৈ অনুৰোধ জনোৱা হৈছে , ধন্যবাদ।।",
    ),
    (
        "demo_bengali_circular.pdf",
        "bn",
        0,
        "পশ্চিমবঙ্গ সরকারের  বিজ্ঞপ্তি ।\n"
        "সকল দপ্তরকে আগামী মাসের মধ্যে  প্রতিবেদন জমা দিতে অনুরোধ করা হচ্ছে।\n"
        "অনুগ্রহ করে চূড়ান্ত নথিটি যাচাই করুন , ধন্যবাদ।",
    ),
    (
        "demo_hindi_order.pdf",
        "hi",
        0,
        "भारत सरकार का कार्यालय आदेश ।\n"
        "सभी विभागों से अनुरोध है  कि वे अपनी रिपोर्ट समय पर प्रस्तुत करें।\n"
        "अंतिम दस्तावेज़ जारी करने से पहले कृपया  पाठ की जांच करें , धन्यवाद।।",
    ),
    (
        "demo_telugu_notice_rotated90.pdf",
        "te",
        90,
        "ఆంధ్రప్రదేశ్ ప్రభుత్వ  ప్రకటన .\n"
        "అన్ని శాఖలు తమ నివేదికలను  సమయానికి సమర్పించాలని కోరడమైనది.\n"
        "తుది పత్రాన్ని ప్రచురించే ముందు దయచేసి పాఠ్యాన్ని సరిచూడండి , ధన్యవాదాలు.",
    ),
]


def main() -> None:
    import fitz

    settings = load_settings()
    out_dir = BASE_DIR / "data" / "demo_pdfs"
    out_dir.mkdir(parents=True, exist_ok=True)

    for fname, lang, rotation, body in SAMPLES:
        font_path = find_indic_font(settings, lang)
        archive = fitz.Archive(str(font_path.parent)) if font_path else fitz.Archive()
        font_css = "sans-serif"
        font_face = ""
        if font_path:
            font_face = f"@font-face {{ font-family: 'IndicDemo'; src: url('{font_path.name}'); }}"
            font_css = "'IndicDemo', sans-serif"

        import io

        buf = io.BytesIO()
        writer = fitz.DocumentWriter(buf)
        rect = fitz.paper_rect("a4")
        where = fitz.Rect(54, 72, rect.width - 54, rect.height - 72)
        html = (
            f"<html><head><style>{font_face} "
            f"body {{ font-family: {font_css}; font-size: 14pt; line-height: 1.7; }}"
            f"</style></head><body><p>{body.replace(chr(10), '<br/>')}</p></body></html>"
        )
        story = fitz.Story(html=html, archive=archive)
        more = True
        while more:
            dev = writer.begin_page(rect)
            more, _filled = story.place(where)
            story.draw(dev)
            writer.end_page()
        writer.close()

        doc = fitz.open(stream=buf.getvalue(), filetype="pdf")
        if rotation in (90, 180, 270):
            doc.load_page(0).set_rotation(rotation)
        target = out_dir / fname
        doc.save(str(target), deflate=True)
        doc.close()
        font_note = font_path.name if font_path else "NO INDIC FONT FOUND"
        print(f"Created {target} (lang={lang}, rot={rotation}, font={font_note})")


if __name__ == "__main__":
    main()
