from pydantic import BaseModel, Field


class InterviewStart(BaseModel):
    role: str = Field(max_length=100)
    difficulty: str = Field(max_length=20)
