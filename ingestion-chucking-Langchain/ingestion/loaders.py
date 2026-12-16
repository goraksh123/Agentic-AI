
import csv
import json
import re

from pathlib import Path
from docx import Document as DocxDocument
from openpyxl import load_workbook
from pptx import Presentation
from bs4 import BeautifulSoup
from pypdf import PdfReader

from langchain_core.documents import Document


class DocumentLoaderRegistry:

    SUPPORTED_EXTENSIONS = {
        ".pdf", ".docx", ".txt", ".md",
        ".csv", ".xlsx", ".pptx", ".html",
        ".htm", ".json", ".py", ".java",
        ".xml"
    }

    def load(self, file_path):

        path = Path(file_path)
        extension = path.suffix.lower()

        if extension not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type: {extension}"
            )

        handlers = {
            ".pdf": self.load_pdf,
            ".docx": self.load_docx,
            ".txt": self.load_text,
            ".md": self.load_text,
            ".csv": self.load_csv,
            ".xlsx": self.load_excel,
            ".pptx": self.load_pptx,
            ".html": self.load_html,
            ".htm": self.load_html,
            ".json": self.load_json,
            ".py": self.load_code,
            ".java": self.load_code,
            ".xml": self.load_xml
        }

        documents = handlers[extension](path)

        if not documents:
            raise ValueError(
                f"No documents extracted from {path.name}"
            )

        # Do not silently index empty or unusable files.
        documents = [
            doc for doc in documents
            if doc.page_content.strip()
        ]

        if not documents:
            raise ValueError(
                f"Document contains no usable text: {path.name}"
            )

        return documents

    @staticmethod
    def load_pdf(path):

        reader = PdfReader(str(path))
        documents = []

        for page_number, page in enumerate(reader.pages, start=1):

            text = page.extract_text() or ""

            if text.strip():

                documents.append(
                    Document(
                        page_content=text,
                        metadata={
                            "page": page_number,
                            "document_unit": "pdf_page"
                        }
                    )
                )

        return documents

    @staticmethod
    def load_docx(path):

        document = DocxDocument(str(path))
        sections = []

        current_heading = "Introduction"
        current_content = []

        def flush():

            if current_content:
                sections.append(
                    Document(
                        page_content="\n".join(current_content),
                        metadata={
                            "heading": current_heading,
                            "document_unit": "docx_section"
                        }
                    )
                )
                current_content.clear()

        for paragraph in document.paragraphs:

            text = paragraph.text.strip()

            if not text:
                continue

            style = paragraph.style.name.lower()

            if style.startswith("heading"):

                flush()
                current_heading = text

            else:
                current_content.append(text)

        # Extract tables too
        for table_number, table in enumerate(
            document.tables, start=1
        ):

            rows = []

            for row in table.rows:

                rows.append(
                    " | ".join(
                        cell.text.strip()
                        for cell in row.cells
                    )
                )

            sections.append(
                Document(
                    page_content="\n".join(rows),
                    metadata={
                        "heading": current_heading,
                        "table_number": table_number,
                        "document_unit": "docx_table"
                    }
                )
            )

        flush()

        return sections

    @staticmethod
    def load_text(path):

        text = path.read_text(
            encoding="utf-8-sig"
        )

        return [
            Document(
                page_content=text,
                metadata={
                    "document_unit": "text"
                }
            )
        ]

    @staticmethod
    def load_csv(path):

        documents = []

        # utf-8-sig handles common Excel-generated CSV files.
        with path.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file)

            if not reader.fieldnames:
                raise ValueError("CSV has no header row")

            for row_number, row in enumerate(
                reader, start=2
            ):

                content = "\n".join(
                    f"{key}: {value}"
                    for key, value in row.items()
                    if value is not None
                )

                documents.append(
                    Document(
                        page_content=content,
                        metadata={
                            "row_number": row_number,
                            "document_unit": "csv_record"
                        }
                    )
                )

        return documents

    @staticmethod
    def load_excel(path):

        workbook = load_workbook(
            filename=str(path),
            read_only=True,
            data_only=True
        )

        documents = []

        try:

            for sheet in workbook.worksheets:

                if sheet.sheet_state != "visible":
                    continue

                rows = sheet.iter_rows(
                    values_only=True
                )

                headers = next(rows, None)

                if not headers:
                    continue

                headers = [
                    str(h) if h is not None
                    else f"column_{i}"
                    for i, h in enumerate(headers)
                ]

                for row_number, row in enumerate(
                    rows, start=2
                ):

                    if not any(v is not None for v in row):
                        continue

                    values = []

                    for key, value in zip(headers, row):

                        if value is not None:
                            values.append(
                                f"{key}: {value}"
                            )

                    documents.append(
                        Document(
                            page_content="\n".join(values),
                            metadata={
                                "sheet_name": sheet.title,
                                "row_number": row_number,
                                "document_unit": "excel_record"
                            }
                        )
                    )

        finally:
            workbook.close()

        return documents

    @staticmethod
    def load_pptx(path):

        presentation = Presentation(str(path))
        documents = []

        for slide_number, slide in enumerate(
            presentation.slides, start=1
        ):

            content = []

            for shape in slide.shapes:

                if shape.has_text_frame:

                    text = shape.text.strip()

                    if text:
                        content.append(text)

                if shape.has_table:

                    for row in shape.table.rows:

                        content.append(
                            " | ".join(
                                cell.text.strip()
                                for cell in row.cells
                            )
                        )

            if content:

                documents.append(
                    Document(
                        page_content="\n".join(content),
                        metadata={
                            "slide_number": slide_number,
                            "document_unit": "pptx_slide"
                        }
                    )
                )

        return documents

    @staticmethod
    def load_html(path):

        html = path.read_text(
            encoding="utf-8-sig"
        )

        soup = BeautifulSoup(
            html,
            "html.parser"
        )

        for element in soup([
            "script", "style", "noscript"
        ]):
            element.decompose()

        title = (
            soup.title.get_text(strip=True)
            if soup.title else path.stem
        )

        text = soup.get_text(
            separator="\n",
            strip=True
        )

        return [
            Document(
                page_content=text,
                metadata={
                    "title": title,
                    "document_unit": "html"
                }
            )
        ]

    @staticmethod
    def load_json(path):

        data = json.loads(
            path.read_text(encoding="utf-8-sig")
        )

        records = data if isinstance(data, list) else [data]

        documents = []

        for index, record in enumerate(records):

            content = json.dumps(
                record,
                ensure_ascii=False,
                indent=2
            )

            documents.append(
                Document(
                    page_content=content,
                    metadata={
                        "record_number": index + 1,
                        "document_unit": "json_record"
                    }
                )
            )

        return documents

    @staticmethod
    def load_code(path):

        text = path.read_text(
            encoding="utf-8-sig"
        )

        return [
            Document(
                page_content=text,
                metadata={
                    "language": path.suffix.lstrip("."),
                    "document_unit": "source_code"
                }
            )
        ]

    @staticmethod
    def load_xml(path):

        text = path.read_text(
            encoding="utf-8-sig"
        )

        return [
            Document(
                page_content=text,
                metadata={
                    "document_unit": "xml"
                }
            )
        ]
