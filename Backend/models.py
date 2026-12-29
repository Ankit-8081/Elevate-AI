from pydantic import BaseModel, Field


class InterviewStart(BaseModel):
    role: str = Field(max_length=100)
    difficulty: str = Field(max_length=20)


class InterviewAnswer(BaseModel):
    question: str
    answer: str