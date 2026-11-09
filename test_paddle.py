import cv2
import numpy as np
import sys
import logging

logging.basicConfig(level=logging.INFO)

def test_paddleocr():
    try:
        from paddleocr import PaddleOCR
    except ImportError as e:
        print(f"FAILED_IMPORT: {e}")
        sys.exit(1)
        
    print("PaddleOCR imported successfully.")
    
    try:
        # Initialize PaddleOCR with lang='en'
        ocr = PaddleOCR(use_textline_orientation=True, lang='en')
        print("PaddleOCR initialized successfully.")
        
        # Create a synthetic image with white background
        img = np.ones((200, 600, 3), dtype=np.uint8) * 255
        
        # Add some text
        font = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(img, 'Test PaddleOCR 123', (50, 100), font, 1.5, (0, 0, 0), 2, cv2.LINE_AA)
        
        # Run inference
        result = ocr.ocr(img, cls=True)
        
        if result and len(result) > 0 and result[0]:
            print("INFERENCE_SUCCESS")
            for line in result[0]:
                print(f"Detected: {line[1][0]} (Confidence: {line[1][1]:.2f})")
        else:
            print("INFERENCE_FAILED: No text detected.")
            sys.exit(1)
            
    except Exception as e:
        print(f"FAILED_INFERENCE: {e}")
        sys.exit(1)

if __name__ == "__main__":
    test_paddleocr()
