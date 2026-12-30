"""SEC EDGAR public-filings research agent."""

from edgar_agent.config import Settings
from edgar_agent.edgar_client import EdgarClient
from edgar_agent.evidence import EvidenceStore
from edgar_agent.agent import EdgarResearchAgent, AgentRunResult

__all__ = [
    "Settings",
    "EdgarClient",
    "EvidenceStore",
    "EdgarResearchAgent",
    "AgentRunResult",
]
__version__ = "0.1.0"
