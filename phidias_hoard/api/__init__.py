from .cut import router as cut_router
from .ui import router as ui_router
from ..scan.api import router as scan_router

ROUTERS = [cut_router, ui_router, scan_router]
