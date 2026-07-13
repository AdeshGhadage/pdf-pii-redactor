import re
import spacy

class PIIDetector:
    def __init__(self):
        try:
            self.nlp = spacy.load("en_core_web_sm")
        except OSError:
            import subprocess
            import sys
            print("Downloading spacy model 'en_core_web_sm'...")
            subprocess.check_call([sys.executable, "-m", "spacy", "download", "en_core_web_sm"])
            self.nlp = spacy.load("en_core_web_sm")
            
        self.email_pattern = re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
        self.phone_pattern = re.compile(r'\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b')

    def detect_pii(self, text: str) -> list:
        """
        Returns a list of unique PII strings found in the text.
        """
        pii_entities = set()
        
        # 1. Regex for Emails and Phones
        emails = self.email_pattern.findall(text)
        phones = self.phone_pattern.findall(text)
        pii_entities.update(emails)
        pii_entities.update(phones)
        
        # 2. NLP for Names, Organizations, Locations (Addresses)
        doc = self.nlp(text)
        for ent in doc.ents:
            # PERSON: People, including fictional.
            # ORG: Companies, agencies, institutions, etc.
            # GPE: Countries, cities, states.
            # LOC: Non-GPE locations, mountain ranges, bodies of water.
            # FAC: Buildings, airports, highways, bridges, etc.
            if ent.label_ in ['PERSON', 'ORG', 'GPE', 'LOC', 'FAC']:
                # Filter out very short or whitespace-only matches
                cleaned_text = ent.text.strip().replace('\n', ' ')
                if len(cleaned_text) > 2:
                    pii_entities.add(cleaned_text)
                    
        return list(pii_entities)
