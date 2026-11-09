import os
import sys
from PIL import Image, ImageDraw, ImageFont

# Ensure antordrishti is in sys.path
sys.path.insert(0, os.path.abspath("antordrishti"))
import main
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QSize, Qt
from ui.main_window import MainWindow
from app.constants import NavPage

app = QApplication.instance() or QApplication(sys.argv)

# Create a sample test image for verification
test_img_path = os.path.abspath("sample_test_doc.png")
img = Image.new("RGB", (650, 900), color=(255, 255, 255))
draw = ImageDraw.Draw(img)
try:
    font_lg = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 26)
    font_md = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 16)
except Exception:
    font_lg = ImageFont.load_default()
    font_md = ImageFont.load_default()

draw.rectangle([(20, 20), (630, 880)], outline=(167, 123, 53), width=2)
draw.text((50, 50), "ANTORDRISHTI FORENSIC EVIDENCE", fill=(32, 43, 60), font=font_lg)
draw.text((50, 110), "Questioned Document & Authenticity Suite", fill=(100, 116, 139), font=font_md)
draw.text((50, 160), "Evidence ID: EVD-000014", fill=(167, 123, 53), font=font_md)
draw.text((50, 210), "Integrity Status: Original Evidence Verified", fill=(22, 163, 74), font=font_md)
draw.text((50, 260), "File Format: PDF / High-Resolution Image", fill=(100, 116, 139), font=font_md)
img.save(test_img_path)

win = MainWindow()
win.resize(1920, 1080)
win.show()
QApplication.processEvents()

# Load real document
win._load_document(test_img_path)
QApplication.processEvents()

doc_page = win._workspace.widget(win._pages[NavPage.DOCUMENT_ANALYSIS.value])
doc_page._update_histogram()
QApplication.processEvents()

out_dir = r"C:\Users\bhatt\.gemini\antigravity\brain\c9f5c771-eece-4fd4-97f6-87a9c9c360c3"

for res_w, res_h in [(1920, 1080), (1366, 768)]:
    win.resize(res_w, res_h)
    QApplication.processEvents()
    
    # 1. Capture Document Examination Workspace
    win._tab_widget.setCurrentIndex(1)
    win._workspace.setCurrentIndex(win._pages[NavPage.DOCUMENT_ANALYSIS.value])
    QApplication.processEvents()
    doc_shot = win.grab()
    doc_shot_path = os.path.join(out_dir, f"verification_workspace_{res_w}x{res_h}.png")
    doc_shot.save(doc_shot_path, "PNG")
    print(f"Captured Examination Workspace ({res_w}x{res_h}): {doc_shot_path}")
    
    # 2. Switch to Dashboard & Capture
    win._tab_widget.setCurrentIndex(0)
    win._workspace.setCurrentIndex(win._pages[NavPage.DASHBOARD.value])
    QApplication.processEvents()
    dash_shot = win.grab()
    dash_shot_path = os.path.join(out_dir, f"verification_dashboard_{res_w}x{res_h}.png")
    dash_shot.save(dash_shot_path, "PNG")
    print(f"Captured Main Dashboard ({res_w}x{res_h}): {dash_shot_path}")
    
    # 3. Switch to OCR Page & Capture
    win._workspace.setCurrentIndex(win._pages[NavPage.OCR.value])
    QApplication.processEvents()
    ocr_shot = win.grab()
    ocr_shot_path = os.path.join(out_dir, f"verification_ocr_{res_w}x{res_h}.png")
    ocr_shot.save(ocr_shot_path, "PNG")
    print(f"Captured OCR Workspace ({res_w}x{res_h}): {ocr_shot_path}")

print("\nAll screen captures and verifications complete!")
win.close()
