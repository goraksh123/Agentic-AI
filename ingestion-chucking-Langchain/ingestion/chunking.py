
from langchain_core.documents import Document

from langchain_text_splitters import (
    RecursiveCharacterTextSplitter,
    MarkdownHeaderTextSplitter,
    Language
)

#One detail: DOCX heading detection is already performed in the loader.
#  The chunker therefore splits within those sections rather than mixing unrelated headings.


class ChunkingStrategyRouter:

    def __init__(self):

        self.recursive = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=150,
            add_start_index=True
        )

        self.markdown_headers = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                ("#", "h1"),
                ("##", "h2"),
                ("###", "h3")
            ],
            strip_headers=False
        )

        self.code_splitters = {
            ".py": RecursiveCharacterTextSplitter.from_language(
                language=Language.PYTHON,
                chunk_size=1200,
                chunk_overlap=150
            ),
            ".java": RecursiveCharacterTextSplitter.from_language(
                language=Language.JAVA,
                chunk_size=1200,
                chunk_overlap=150
            )
        }

    def split(self, documents, extension):

        extension = extension.lower()

        if extension == ".md":
            return self.split_markdown(documents)

        if extension in [".py", ".java"]:
            return self.split_code(
                documents,
                extension
            )

        if extension in [".csv", ".xlsx", ".pptx"]:
            return self.split_structured(documents)

        if extension == ".docx":
            return self.split_heading_sections(documents)

        # PDF, TXT, HTML, XML and JSON:
        # recursive fallback, preserving loader metadata.
        return self.recursive.split_documents(documents)

    def split_markdown(self, documents):

        results = []

        for document in documents:

            sections = self.markdown_headers.split_text(
                document.page_content
            )

            for section in sections:

                section.metadata.update(
                    document.metadata
                )

                if len(section.page_content) > 1200:

                    results.extend(
                        self.recursive.split_documents(
                            [section]
                        )
                    )

                elif section.page_content.strip():

                    results.append(section)

        return results

    def split_code(self, documents, extension):

        splitter = self.code_splitters[extension]

        return splitter.split_documents(documents)

    def split_structured(self, documents):

        # Preserve each row/slide as a logical record.
        # Split only oversized records.
        results = []

        for document in documents:

            if len(document.page_content) > 1500:

                results.extend(
                    self.recursive.split_documents(
                        [document]
                    )
                )

            else:
                results.append(document)

        return results

    def split_heading_sections(self, documents):

        results = []

        for document in documents:

            if len(document.page_content) > 1200:

                results.extend(
                    self.recursive.split_documents(
                        [document]
                    )
                )

            else:
                results.append(document)

        return results
