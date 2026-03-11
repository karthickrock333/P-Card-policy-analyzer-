import os
import sys
import docx
import logging
import json
from datetime import datetime

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("BatchProcess")

# Add project parent to sys.path
sys.path.insert(0, os.path.dirname(os.getcwd()))

from agents.orchestrator import process_query

def extract_questions(file_path):
    """Extracts questions and cleans up headers from docx."""
    doc = docx.Document(file_path)
    questions = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        # Skip numbering if present
        if '.' in text[:5]:
            text = text.split('.', 1)[1].strip()
        
        # Skip known headers or generic notes based on pattern or content
        if text.endswith(':') or "questions" in text.lower() or "Redirect users" in text:
            logger.info(f"Skipping potential header/note: {text}")
            continue
            
        questions.append(text)
    return questions

def run_batch():
    input_file = r"doc/P-Card Questions.docx"
    output_file = r"doc/P-Card_Answers.txt"
    
    if not os.path.exists(input_file):
        logger.error(f"Input file not found: {input_file}")
        return

    questions = extract_questions(input_file)
    logger.info(f"Processing {len(questions)} questions...")

    with open(output_file, "w", encoding="utf-8") as f:
        f.write(f"P-Card QA Report - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("="*80 + "\n\n")

        for i, q in enumerate(questions, 1):
            logger.info(f"Processing ({i}/{len(questions)}): {q}")
            try:
                result = process_query(question=q, session_id=f"batch_test_{i}")
                
                f.write(f"Question {i}: {q}\n")
                f.write(f"Answer: {result['answer']}\n")
                sources = result.get('sources', [])
                if sources:
                    f.write(f"Sources: {', '.join([os.path.basename(s) for s in sources])}\n")
                else:
                    f.write("Sources: None found\n")
                f.write("-" * 40 + "\n\n")
            except Exception as e:
                logger.error(f"Error processing question '{q}': {e}")
                f.write(f"Question {i}: {q}\n")
                f.write(f"Error: {str(e)}\n\n")

    logger.info(f"Batch processing complete. Results saved to {output_file}")

if __name__ == "__main__":
    run_batch()
