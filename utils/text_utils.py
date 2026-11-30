import re
from typing import List


def normalize_citations(answer):
    answer = re.sub(r"[\[\u3010\uff3b][\s\u200b\ufeff]*[\]\u3011\uff3d]", "", answer)
    def expand_range(match):
        first, last = int(match[1]), int(match[2])
        if not 0 < first <= last < first + 100:
            return "[S0]"  # Rejected by the existing grounding check.
        return " ".join(f"[S{n}]" for n in range(first, last + 1))

    answer = re.sub(r"[\[\u3010\uff3b]\s*S(\d{1,6})\s*[-\u2010-\u2014]\s*S(\d{1,6})\s*[\]\u3011\uff3d]", expand_range, answer)
    pattern = r"[\[\u3010\uff3b]\s*(S[0-9]+(?:\s*[,;]\s*S[0-9]+)*)\s*[\]\u3011\uff3d]"
    return re.sub(pattern, lambda match: " ".join(
        f"[{citation}]" for citation in re.findall(r"S[0-9]+", match[1])
    ), answer)


def display_answer(answer, sources):
    references = {row["citation_id"]: row["reference"] for row in sources}
    text = re.sub(r"\[S\d+\]", "", normalize_citations(answer))
    text = re.sub(r"\(\s*(?:see\s*)?\)", "", text, flags=re.I)
    text = re.sub(r"\bS\d+\b", lambda match: references.get(match[0], "the passage"), text)
    text = re.sub(r"[^\S\n]+([.,!?;:\u0964])", r"\1", text)
    return re.sub(r"[^\S\n]{2,}", " ", text).strip()


class TextChunker:
    def __init__(self, chunk_size: int = 400, overlap: int = 100):
        if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
            raise ValueError("Chunk size must be positive and overlap must be smaller than the chunk size")
        self.chunk_size = chunk_size
        self.overlap = overlap
    
    def chunk_text(self, text: str) -> List[str]:
        """Split text into overlapping chunks"""
        if not text or len(text) < self.chunk_size:
            return [text] if text else []
        
        chunks = []
        start = 0
        
        while start < len(text):
            end = start + self.chunk_size
            
            # If this is not the last chunk, try to break at sentence boundary
            if end < len(text):
                # Look for sentence ending within the overlap region
                sentence_end = self._find_sentence_boundary(text, end - self.overlap, end)
                if sentence_end > start:
                    end = sentence_end
            
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)

            if end >= len(text):
                break
            
            # Move start position with overlap
            start = max(start + 1, end - self.overlap)
            
            # Break if we're not making progress
            if start >= len(text):
                break
        
        return chunks
    
    def _find_sentence_boundary(self, text: str, start: int, end: int) -> int:
        """Find the best sentence boundary within the given range"""
        # Look for sentence endings (., !, ?, ||)
        sentence_pattern = r'[.!?।॥]\s+'
        
        # Search backwards from end to start
        matches = list(re.finditer(sentence_pattern, text[start:end]))
        if matches:
            return start + matches[-1].end()
        
        # If no sentence boundary found, look for other boundaries
        # Look for paragraph breaks
        paragraph_match = re.search(r'\n\s*\n', text[start:end])
        if paragraph_match:
            return start + paragraph_match.end()
        
        # Look for clause boundaries
        clause_pattern = r'[,;]\s+'
        for match in re.finditer(clause_pattern, text[start:end]):
            return start + match.end()
        
        # Return original end if no good boundary found
        return end

class TextNormalizer:
    @staticmethod
    def normalize_sanskrit(text: str) -> str:
        """Normalize Sanskrit text for better processing"""
        if not text:
            return text
        
        # Remove extra whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        
        # Handle common Sanskrit punctuation
        text = text.replace('।', '.')
        text = text.replace('॥', '||')
        
        return text
    
    @staticmethod
    def normalize_query(query: str) -> str:
        """Normalize user query for better matching"""
        if not query:
            return query
        
        # Convert to lowercase for better matching
        query = query.lower().strip()
        
        # Remove extra whitespace
        query = re.sub(r'\s+', ' ', query)
        
        return query
    
    @staticmethod
    def extract_verse_reference(text: str) -> str:
        """Extract verse reference (chapter.verse) from text"""
        # Look for patterns like "1.1", "Chapter 1 Verse 2", etc.
        patterns = [
            r'(\d+)\.(\d+)',
            r'chapter\s+(\d+)\s+verse\s+(\d+)',
            r'ch\.\s*(\d+)\s*v\.\s*(\d+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text.lower())
            if match:
                if len(match.groups()) == 2:
                    return f"{match.group(1)}.{match.group(2)}"
        
        return ""
