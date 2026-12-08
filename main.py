"""
Todo List API
A simple FastAPI application that stores todos in a local SQLite database
and exposes CRUD endpoints for listing, reading, creating, updating, and deleting them.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

import uvicorn
from fastapi import FastAPI, HTTPException, status
from fastapi_mcp import FastApiMCP
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# App and database setup
# ---------------------------------------------------------------------------

# OpenAPI metadata shown on the interactive docs at /docs and /redoc.
app = FastAPI(
    title="Todo List API",
    description="Create, read, update, and delete todo items stored in SQLite.",
    version="1.0.0",
)

# Database file lives next to this module so the app stays self-contained.
DATABASE_PATH = Path(__file__).resolve().parent / "todos.db"


@contextmanager
def get_connection() -> Generator[sqlite3.Connection, None, None]:
    """Yield a SQLite connection that commits on success and always closes."""
    connection = sqlite3.connect(DATABASE_PATH)
    # Return rows as dict-like objects so responses can be built by column name.
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    """Create the todos table if it does not already exist."""
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS todos (
                todo_id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0
            )
            """
        )


# Build the schema as soon as the module is imported.
init_db()


# ---------------------------------------------------------------------------
# Request and response models
# ---------------------------------------------------------------------------


class TodoCreate(BaseModel):
    """Payload for creating a todo. Completion defaults to false."""

    content: str = Field(..., min_length=1, description="Text of the todo item")
    completed: bool = Field(default=False, description="Whether the todo is done")


class TodoUpdate(BaseModel):
    """Payload for replacing the content and completion state of a todo."""

    content: str = Field(..., min_length=1, description="Updated text of the todo")
    completed: bool = Field(..., description="Updated completion state")


class Todo(BaseModel):
    """A todo as stored and returned by the API."""

    todo_id: int = Field(..., description="Primary key")
    content: str = Field(..., description="Text of the todo item")
    completed: bool = Field(..., description="Whether the todo is done")


def row_to_todo(row: sqlite3.Row) -> Todo:
    """Map a database row to a Todo. SQLite stores booleans as 0 or 1."""
    return Todo(
        todo_id=row["todo_id"],
        content=row["content"],
        completed=bool(row["completed"]),
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.get("/", tags=["Root"], operation_id="read_root")
def read_root() -> dict[str, str]:
    """Return a short welcome message for the API."""
    return {"message": "Welcome to the Todo List API"}


@app.get(
    "/todos",
    response_model=list[Todo],
    tags=["Todos"],
    operation_id="get_todos",
)
def get_todos() -> list[Todo]:
    """Return every todo, newest id last."""
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT todo_id, content, completed FROM todos ORDER BY todo_id"
        ).fetchall()
    return [row_to_todo(row) for row in rows]


@app.get(
    "/todos/{todo_id}",
    response_model=Todo,
    tags=["Todos"],
    operation_id="get_todo",
)
def get_todo(todo_id: int) -> Todo:
    """Return one todo by its primary key."""
    with get_connection() as connection:
        row = connection.execute(
            "SELECT todo_id, content, completed FROM todos WHERE todo_id = ?",
            (todo_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Todo {todo_id} not found",
        )
    return row_to_todo(row)


@app.post(
    "/todos",
    response_model=Todo,
    status_code=status.HTTP_201_CREATED,
    tags=["Todos"],
    operation_id="create_todo",
)
def create_todo(payload: TodoCreate) -> Todo:
    """Insert a new todo and return the stored record, including its id."""
    with get_connection() as connection:
        cursor = connection.execute(
            "INSERT INTO todos (content, completed) VALUES (?, ?)",
            (payload.content, int(payload.completed)),
        )
        todo_id = cursor.lastrowid
        row = connection.execute(
            "SELECT todo_id, content, completed FROM todos WHERE todo_id = ?",
            (todo_id,),
        ).fetchone()
    return row_to_todo(row)


@app.put(
    "/todos/{todo_id}",
    response_model=Todo,
    tags=["Todos"],
    operation_id="update_todo",
)
def update_todo(todo_id: int, payload: TodoUpdate) -> Todo:
    """Replace the content and completion state of an existing todo."""
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE todos
            SET content = ?, completed = ?
            WHERE todo_id = ?
            """,
            (payload.content, int(payload.completed), todo_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Todo {todo_id} not found",
            )
        row = connection.execute(
            "SELECT todo_id, content, completed FROM todos WHERE todo_id = ?",
            (todo_id,),
        ).fetchone()
    return row_to_todo(row)


@app.delete(
    "/todos/{todo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Todos"],
    operation_id="delete_todo",
)
def delete_todo(todo_id: int) -> None:
    """Remove a todo. Responds with 204 when the row is gone."""
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM todos WHERE todo_id = ?",
            (todo_id,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Todo {todo_id} not found",
            )


# ---------------------------------------------------------------------------
# MCP mount and local entry point
# ---------------------------------------------------------------------------

mcp = FastApiMCP(
    app,
    include_operations=[
        "get_todos",
        "get_todo",
        "create_todo",
        "update_todo",
        "delete_todo",
    ],
)
mcp.mount()

# if __name__ == "__main__":
#     uvicorn.run(app, host="127.0.0.1", port=8000)