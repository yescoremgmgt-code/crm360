from pydantic import BaseModel, Field

from app.schemas.user import UserOut


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class LoginOut(BaseModel):
    user: UserOut
    must_change_password: bool


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)
