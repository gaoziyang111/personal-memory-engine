from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .consolidation import ConsolidationService
from .core.backup import BackupService
from .core.context_builder import ContextBuilder
from .core.memory_manager import MemoryManager
from .extraction import ExtractionService
from .llm import EmbeddingClient, LLMClient
from .retrieval import HybridRetriever, KeywordRetriever, SemanticRetriever
from .storage import Database, MarkdownMirror, MemoryRepository


@dataclass
class Runtime:
    settings: Settings
    database: Database
    repository: MemoryRepository
    manager: MemoryManager
    retriever: HybridRetriever
    extractor: ExtractionService
    context: ContextBuilder
    backup: BackupService
    llm: LLMClient
    embeddings: EmbeddingClient

    @classmethod
    def create(cls, settings: Settings | None = None) -> Runtime:
        settings = settings or Settings.from_env()
        settings.ensure_directories()
        database = Database(settings.db_path)
        repository = MemoryRepository(database)
        repository.initialize()
        markdown = MarkdownMirror(settings.markdown_dir)
        consolidation = ConsolidationService(settings.similarity_threshold)
        manager = MemoryManager(repository, markdown, settings, consolidation)
        llm = LLMClient(settings)
        embeddings = EmbeddingClient(settings)
        keyword = KeywordRetriever(repository, settings)
        semantic = SemanticRetriever(repository, settings, embeddings)
        retriever = HybridRetriever(repository, settings, keyword, semantic)
        extractor = ExtractionService(repository, settings, llm, manager)
        context = ContextBuilder(retriever, settings)
        backup = BackupService(settings, database, repository, manager.sync_markdown)
        manager.sync_markdown()
        return cls(
            settings=settings,
            database=database,
            repository=repository,
            manager=manager,
            retriever=retriever,
            extractor=extractor,
            context=context,
            backup=backup,
            llm=llm,
            embeddings=embeddings,
        )
