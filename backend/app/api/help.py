from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
from app.services.help_service import get_help_suggestions

router = APIRouter()

class HelpRequest(BaseModel):
    last_piet_message: str
    history: Optional[List[dict]] = []

@router.post("/api/help")
async def get_help(request: HelpRequest):
    try:
        suggestions = await get_help_suggestions(request.last_piet_message)
        return {"suggestions": suggestions}
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Erro ao gerar ajuda: {error}")
