from typing import Literal, Optional
from pydantic import BaseModel, Field


RetrievalStrategy = Literal[
    "similarity",
    "mmr",
    "hybrid",
    "multi_query",
    "parent_child",
    "hybrid_rerank",
]


class RetrievalPlan(BaseModel):

    strategy: RetrievalStrategy

    confidence: float = Field(
        ge=0.0,
        le=1.0
    )

    reason: str

    top_k: int = Field(
        default=5,
        ge=1,
        le=20
    )

    rerank: bool = False

    query_rewrite: bool = False

    requested_year: Optional[int] = None

    requested_department: Optional[str] = None





    #Notice that the plan contains only a limited set of supported strategies. The model cannot invent a new retriever or arbitrary backend operation.