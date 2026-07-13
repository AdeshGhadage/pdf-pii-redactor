import os
from src.pdf_processor import PDFProcessor
from src.pii_detector import PIIDetector

def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    input_pdf = os.path.join(base_dir, "input", "Red Herring Prospectus.pdf")
    output_pdf = os.path.join(base_dir, "output", "Red_Herring_Prospectus_PII_Highlighted.pdf")
    output_json = os.path.join(base_dir, "output", "extracted_words.json")
    
    if not os.path.exists(input_pdf):
        print(f"Error: Input PDF not found at {input_pdf}")
        return

    print("Initializing PII Detector (this may take a moment to load NLP models)...")
    detector = PIIDetector()
    
    print(f"Processing PDF: {input_pdf}")
    processor = PDFProcessor(input_pdf)
    
    # 1. Extract words along with their bounding boxes and save to JSON
    print("Extracting words and bounding boxes...")
    processor.export_words_to_json(output_json)
    
    # 2. Detect PII and highlight it
    print("Detecting PII and highlighting...")
    processor.highlight_pii(detector, output_pdf)
    
    print("Done! The results are saved in the 'output' directory.")

if __name__ == "__main__":
    main()
