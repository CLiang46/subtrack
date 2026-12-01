from pydantic import BaseModel, Field


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    otp: str | None = Field(default=None, max_length=32)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    role: str


class UserOut(BaseModel):
    username: str
    role: str
    mfa_enabled: bool
    transactions: int


class PasswordChange(BaseModel):
    old_password: str
    new_password: str = Field(max_length=256)


class PasswordOnly(BaseModel):
    password: str


class MFASetup(BaseModel):
    secret: str
    uri: str
    qr_svg: str


class MFAEnable(BaseModel):
    secret: str
    code: str


class RecoveryCodes(BaseModel):
    codes: list[str]


class ApiKeyCreate(BaseModel):
    name: str = Field(default="key", max_length=64)


class ApiKeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: str
    last_used_at: str | None = None


class ApiKeyCreated(ApiKeyOut):
    key: str


class BudgetIn(BaseModel):
    budget: float = Field(ge=0, le=100000)


class SimulateIn(BaseModel):
    cancel: list[str] = []


class HouseholdIn(BaseModel):
    assignments: dict[str, list[str]]
    payers: dict[str, str]
