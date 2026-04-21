
from fastapi import Request
from fastapi.templating import Jinja2Templates

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app: FastAPI = FastAPI()

#new code with SQL model for the chat message
from sqlmodel import SQLModel, Field, create_engine, Session, select

# A single chat message sent by one user.
class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    message: str

sqlite_url = "sqlite:///store.db"

engine = create_engine(
    sqlite_url,
    connect_args={"check_same_thread": False}
)

def create_db_and_tables():
    SQLModel.metadata.create_all(engine)


class PollResponse(SQLModel):
    messages: list[ChatMessage]

class SendResponse(SQLModel):
    ok: bool

#New code for serving the chat client page
templates = Jinja2Templates(directory="templates")

#New code for serving the chat client page
#Goal : Serve the chat client page at the /chat endpoint with the jinja2template.
@app.get("/chat")
async def chat(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="chat_0.html",
        context={}
    )

#Goal create the database and tables at application startup.
@app.on_event("startup")
def on_startup():
    create_db_and_tables()

@app.get("/poll", response_model=PollResponse)
async def poll() -> PollResponse:
    """Return the current message history. Returns HTTP 200 on success."""
    with Session(engine) as session:
        statement = select(ChatMessage).order_by(ChatMessage.id)
        messages = session.exec(statement).all()

    return PollResponse(messages=messages)

@app.post("/send", response_model=SendResponse)
async def send(msg: ChatMessage) -> SendResponse:
    """Store one new chat message. Returns HTTP 200 on success."""
    with Session(engine) as session:
        session.add(msg)
        session.commit()
    return SendResponse(ok=True)
