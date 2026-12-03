import logging
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.help_service import get_help_suggestions

logger = logging.getLogger("piet.help_api")

router = APIRouter()

class HelpRequest(BaseModel):
    last_piet_message: str
    history: List[dict] = Field(default_factory=list)

@router.post("/api/help")
async def get_help(request: HelpRequest):
    try:
        suggestions = await get_help_suggestions(request.last_piet_message)
        return {"suggestions": suggestions}
    except Exception as error:
        # get_help_suggestions já degrada para o pool de fallback; se lançar,
        # logamos o detalhe técnico e devolvemos mensagem limpa ao cliente.
        logger.error("[PIET] Erro ao gerar ajuda: %s", error)
        raise HTTPException(status_code=500, detail="Erro ao gerar ajuda.")
