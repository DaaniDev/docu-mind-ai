from pydantic import BaseModel


class PageText(BaseModel):
    """Extracted text for one page. `page_number` is 1-based for PDFs, None for plain text."""

    page_number: int | None
    text: str
