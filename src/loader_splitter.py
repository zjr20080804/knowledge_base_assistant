from langchain_community.document_loaders import TextLoader
import src.config as cfg
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import DirectoryLoader, TextLoader

from src.api.logger import logger

def load_split():
    loader = DirectoryLoader(
        str(cfg.knowledge_dir),
        glob="**/*.txt",
        loader_cls=TextLoader,
        loader_kwargs={"encoding": "utf-8"},
    )
    docs = loader.load()

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=200,
        chunk_overlap=50,
        separators=["\n\n", "\n", "。", "！", "？", "；", "，", "、", " ", ""],
    )
    chunks = splitter.split_documents(docs)
    logger.info(
        "loader.split",
        extra={
            "event": "lifecycle",
            "component": "loader",
            "docs": len(docs),
            "chunks": len(chunks),
        },
    )
    return chunks

