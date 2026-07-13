import fitz  # PyMuPDF
import json
import os
from typing import List, Dict, Any

class PDFProcessor:
    def __init__(self, input_path: str):
        self.input_path = input_path
        self.doc = fitz.open(input_path)
        
    def extract_words_and_bboxes(self) -> List[Dict[str, Any]]:
        """
        Extracts all words along with their exact coordinates.
        Returns a list of dictionaries with page, word, and coordinates.
        """
        extracted_data = []
        
        for page_num in range(len(self.doc)):
            page = self.doc.load_page(page_num)
            words = page.get_text("words")
            
            for w in words:
                x0, y0, x1, y1, word, block_no, line_no, word_no = w
                extracted_data.append({
                    "page": page_num + 1,
                    "word": word,
                    "bbox": {
                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1
                    }
                })
                
        return extracted_data

    def export_words_to_json(self, output_json_path: str):
        """Extracts words and saves them to a JSON file."""
        data = self.extract_words_and_bboxes()
        os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
        with open(output_json_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)
        print(f"Exported {len(data)} words with bounding boxes to {output_json_path}")

    def highlight_pii(self, pii_detector, output_pdf_path: str):
        """
        Detects PII on each page, finds its exact coordinates, and highlights it.
        Saves the resulting PDF to output_pdf_path.
        """
        for page_num in range(len(self.doc)):
            page = self.doc.load_page(page_num)
            text = page.get_text("text")
            
            # Detect PII in the page text
            pii_strings = pii_detector.detect_pii(text)
            
            highlights_added = 0
            for pii_text in pii_strings:
                # search_for finds exact coordinates of the given text
                text_instances = page.search_for(pii_text)
                for inst in text_instances:
                    annot = page.add_highlight_annot(inst)
                    annot.update()
                    highlights_added += 1
            
            if highlights_added > 0:
                print(f"Page {page_num + 1}: Highlighted {highlights_added} PII instances.")
                
        os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
        self.doc.save(output_pdf_path)
        print(f"Saved highlighted PDF to {output_pdf_path}")
