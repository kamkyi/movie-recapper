from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from recapper.core import db
from recapper.pipeline.transcribe import engines
from recapper.services import hardware, models

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("")
async def system_info() -> dict:
    hw = await run_in_threadpool(hardware.info)
    inv = await run_in_threadpool(models.inventory)
    eng = await run_in_threadpool(engines.describe)
    choice = db.get_setting("transcribe_engine", "auto")
    auto = next((n for n in engines.auto_order() if any(e.name == n and e.available for e in eng)), None)
    return {
        "hardware": hw,
        "models": inv,
        "transcription": {
            "choice": choice,
            "auto_pick": auto,
            "engines": [e.__dict__ for e in eng],
        },
    }
