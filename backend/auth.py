from fastapi import HTTPException, Header
from config import settings
from typing import Optional

def verify_password(x_password: Optional[str] = Header(None)):
    if x_password != settings.upload_password:
        raise HTTPException(status_code=401, detail="密码错误")
    return True
