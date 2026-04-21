
from fastapi import Request
from fastapi.templating import Jinja2Templates

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from sqlmodel import SQLModel, Field, create_engine, Session, select
from sqlmodel import Relationship

app: FastAPI = FastAPI()

class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    password_hash: str

    messages: list["ChatMessage"] = Relationship(back_populates="user")

# A single chat message sent by one user.
class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    message: str

    #adding user_id and relationship to the User model
    user_id: int = Field(foreign_key="user.id")
    user: User | None = Relationship(back_populates="messages")

    #adding room_id and relationship to the ChatRoom model
    room_id: int | None = Field(default=None, foreign_key="chatroom.id")

#new class for user session management
class UserSession(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    token: str

    user_id: int = Field(foreign_key="user.id")
    user: User | None = Relationship()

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

class AuthRequest(SQLModel):
    name: str
    password: str

class ChatRoom(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str

    owner_id: int = Field(foreign_key="user.id")

class RoomAccess(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)

    room_id: int = Field(foreign_key="chatroom.id")
    user_id: int = Field(foreign_key="user.id")

#New code for serving the chat client page
templates = Jinja2Templates(directory="templates")

from fastapi.responses import RedirectResponse

@app.get("/chat")
async def chat(request: Request):
    user = get_current_user(request)

    print("USER =", user)

    if not user:
        print("REDIRECT")
        return RedirectResponse(url="/login", status_code=303)

    print("NO REDIRECT")

    return templates.TemplateResponse(
        request=request,
        name="chat_1.html",
        context={"user_name": user.name}
    )

@app.get("/chat/{room_name}")
async def chat_room(room_name: str, request: Request):
    user = get_current_user(request)

    if not user:
        return RedirectResponse("/login")

    with Session(engine) as session:
        room = session.exec(
            select(ChatRoom).where(ChatRoom.name == room_name)
        ).first()

        if not room:
            room = ChatRoom(name=room_name, owner_id=user.id)
            session.add(room)
            session.commit()
            session.refresh(room)

        allowed = (room.owner_id == user.id or can_access_room(user, room, session))

        return templates.TemplateResponse(
            request=request,
            name="chat_2.html",
            context={
                "room_name": room_name,
                "user_name": user.name,
                "allowed": allowed,
                "is_owner": room.owner_id == user.id
            }
        )

#Goal: create the database and tables at application startup.
@app.on_event("startup")
def on_startup():
    create_db_and_tables()

#mdified poll to fetch messages from the database and include the user name in the response
@app.get("/poll")
async def poll():
    with Session(engine) as session:
        messages = session.exec(select(ChatMessage)).all()

        result = [
            {
                "name": m.user.name if m.user else "???",
                "message": m.message
            }
            for m in messages
        ]

    return {"messages": result}

@app.get("/poll/{room_name}")
async def poll_room(room_name: str, request: Request):
    user = get_current_user(request)
    if not user:
        raise HTTPException(401)

    with Session(engine) as session:
        room = session.exec(
            select(ChatRoom).where(ChatRoom.name == room_name)
        ).first()

        if not room or not can_access_room(user, room, session):
            raise HTTPException(403)

        messages = session.exec(
            select(ChatMessage).where(ChatMessage.room_id == room.id)
        ).all()

        result = [
            {"name": m.user.name, "message": m.message}
            for m in messages
        ]

    return {"messages": result}


#modified send to check for user authentication and store the user_id with the message
@app.post("/send")
async def send(msg: dict, request: Request):
    user = get_current_user(request)

    if not user:
        raise HTTPException(status_code=401)

    with Session(engine) as session:
        message = ChatMessage(
            message=msg["message"],
            user_id=user.id
        )
        session.add(message)
        session.commit()

    return {"ok": True}

@app.post("/send/{room_name}")
async def send_room(room_name: str, msg: dict, request: Request):
    user = get_current_user(request)
    if not user:
        raise HTTPException(401)

    with Session(engine) as session:
        room = session.exec(
            select(ChatRoom).where(ChatRoom.name == room_name)
        ).first()

        if not room or not can_access_room(user, room, session):
            raise HTTPException(403)

        message = ChatMessage(
            message=msg["message"],
            user_id=user.id,
            room_id=room.id
        )

        session.add(message)
        session.commit()

    return {"ok": True}

@app.get("/login")
async def login_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login_0.html",
        context={}
    )

@app.post("/rooms/{room_name}/allow")
async def allow_user(room_name: str, data: dict, request: Request):
    user = get_current_user(request)

    if not user:
        raise HTTPException(401)

    with Session(engine) as session:
        room = session.exec(
            select(ChatRoom).where(ChatRoom.name == room_name)
        ).first()

        #only the owner can allow access
        if room.owner_id != user.id:
            raise HTTPException(403)

        target = session.exec(
            select(User).where(User.name == data["name"])
        ).first()

        if not target:
            raise HTTPException(404, "User not found")

        access = RoomAccess(room_id=room.id, user_id=target.id)
        session.add(access)
        session.commit()

    return {"ok": True}

from fastapi import HTTPException
from fastapi.responses import RedirectResponse
from fastapi import Response

@app.post("/register")
async def register(data: AuthRequest, response: Response):
    with Session(engine) as session:
        existing = session.exec(
            select(User).where(User.name == data.name)
        ).first()

        if existing:
            raise HTTPException(status_code=400, detail="User exists")

        user = User(
            name=data.name,
            password_hash=hash_password(data.password)
        )

        session.add(user)
        session.commit()
        session.refresh(user)

        token = create_token()

        user_session = UserSession(token=token, user_id=user.id)
        session.add(user_session)
        session.commit()

        response.set_cookie("session_token", token)

        return {"ok": True}
    
@app.post("/login")
async def login(data: AuthRequest, response: Response):
    with Session(engine) as session:
        user = session.exec(
            select(User).where(User.name == data.name)
        ).first()

        if not user:
            raise HTTPException(status_code=400, detail="Invalid credentials")

        if user.password_hash != hash_password(data.password):
            raise HTTPException(status_code=400, detail="Invalid credentials")

        token = create_token()

        user_session = UserSession(token=token, user_id=user.id)
        session.add(user_session)
        session.commit()

        response.set_cookie("session_token", token)

        return {"ok": True}
    

#Goal : password hashing and token generation for user authentication
import hashlib
def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

import secrets
def create_token() -> str:
    return secrets.token_hex(16)

#Goal : user registration and login
def get_current_user(request: Request):
    token = request.cookies.get("session_token")
    print("TOKEN =", token)

    if not token:
        return None

    with Session(engine) as session:
        statement = select(UserSession).where(UserSession.token == token)
        user_session = session.exec(statement).first()

        print("USER_SESSION =", user_session)

        if not user_session:
            return None

        return user_session.user
    

def can_access_room(user, room, session):
    if room.owner_id == user.id:
        return True

    access = session.exec(
        select(RoomAccess).where(
            RoomAccess.room_id == room.id,
            RoomAccess.user_id == user.id
        )
    ).first()

    return access is not None